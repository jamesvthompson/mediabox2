"""Fault injection without a Docker host or user credentials."""
from contextlib import redirect_stderr
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lib'))
import engine
import settings
import project
import stacks


class Core(unittest.TestCase):
    def setUp(self):
        self.apps=settings.catalog()
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.addCleanup(settings.PROJECT.reset,settings.PROJECT.set(self.root))
        self.env=settings.defaults(self.root,'192.0.2.180','192.0.2.128/25')
        self.env.update(MEDIABOX_SERVICES='jellyfin', MB_STORAGE='{}')

    def test_lock_selects_the_requested_repository(self):
        digest = '@sha256:'+'a'*64
        plex = 'plexinc/pms-docker'+digest
        other = 'unrelated/image'+digest
        self.assertEqual(engine.image_lock('plexinc/pms-docker:beta',[other,plex]),plex)
        self.assertEqual(engine.image_lock('postgres:18',['docker.io/library/postgres'+digest]),
                         'docker.io/library/postgres'+digest)
        for refs in (None,[other],[plex,'plexinc/pms-docker@sha256:'+'b'*64]):
            with self.assertRaisesRegex(ValueError,'unique digest'):
                engine.image_lock('plexinc/pms-docker:latest',refs)

    def test_single_source(self):
        data=self.env.copy()
        data['PIAPASS']="example $HOME= # ' and \\" + '"'
        f=self.root/'.env'
        settings.atomic(f,settings.encode(data))
        self.assertEqual(data,settings.read_env(f))
        self.assertEqual(0o600,f.stat().st_mode & 0o777)
        f.write_text('MEDIABOX_SERVICES=plex\n')
        with self.assertRaises(ValueError):
            settings.read_env(f)

    def test_invalid_config(self):
        for key,val in [('MEDIABOX_SERVICES',''),('MEDIABOX_SERVICES','x'),
                        ('CIDR_ADDRESS','192.0.2.0/25'),('DLDIR','/'),
                        ('COMPOSE_PROJECT_NAME','-test'),('TVDIR','relative/path')]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                settings.validate({**self.env,key:val},self.apps)

    def test_deps(self):
        self.assertEqual(['tdarr-node','tdarr'],settings.resolve(['tdarr-node','tdarr-node'],self.apps))
        for name in ('homer','dashy'):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError,'Unknown service'):
                settings.resolve([name],self.apps)
        with self.assertRaises(ValueError):
            settings.resolve(['seerr','overseerr'],self.apps)

    def test_interface_mask(self):
        with patch.object(settings.subprocess,'run',return_value=Mock(returncode=0,stdout=json.dumps(
                [{'ifname':'eth0','addr_info':[{'scope':'global','local':'192.0.2.180','prefixlen':25}]}]))):
            self.assertEqual(settings.addresses(),{'192.0.2.180':'192.0.2.128/25'})

    def test_rendered_empty_fails(self):
        stack=engine.Stack(self.env,self.apps)
        with patch.object(stack,'call',return_value='{"services":{}}'),self.assertRaises(ValueError):
            stack.model()

    def test_no_implicit_orphan_removal(self):
        stack=engine.Stack(self.env,self.apps)
        with patch.object(stack,'call',side_effect=RuntimeError('exit 42')) as run:
            with self.assertRaises(RuntimeError):
                stack.up()
            self.assertNotIn('--remove-orphans',run.call_args.args)

    @patch.object(engine.time,'sleep',lambda _:None)
    def test_bad_pull_does_not_stop_or_save(self):
        stack=engine.Stack(self.env,self.apps)
        with patch.object(engine,'check_project'), patch.object(engine,'mount_ids'), \
             patch.object(engine,'snapshot') as snap, patch.object(engine,'atomic') as save, \
             patch.object(engine.Stack,'model',return_value={'jellyfin':{'image':'jellyfin/jellyfin'}}), \
             patch.object(engine.Stack,'call',side_effect=RuntimeError('pull failed')):
            with self.assertRaisesRegex(RuntimeError,'pull failed'):
                engine.deploy(self.env,self.apps)
            snap.assert_not_called()
            save.assert_not_called()

    def test_rate_limit_waits_before_retrying_without_exposing_registry_details(self):
        stack=engine.Stack(self.env,self.apps)
        limited=Mock(returncode=1,stderr="toomanyrequests: private-registry-detail")
        model={'jellyfin':{'image':'jellyfin/jellyfin'}}
        with patch.dict(engine.os.environ,MB_WORKER='1'), patch.object(engine.subprocess,'run',return_value=limited), \
                patch.object(engine.time,'sleep') as delay, redirect_stderr(StringIO()), \
                self.assertRaises(engine.RegistryBusy) as err:
            stack.lock_images(model,self.root/'lock')
        self.assertEqual([c.args[0] for c in delay.call_args_list],[65,130])
        self.assertNotIn('private-registry-detail',str(err.exception))
        self.assertFalse((self.root/'lock').exists())

    def test_scope_uses_own_controls_and_own_lock(self):
        (self.root/'.env').write_text('incomplete')
        with patch.object(stacks, 'ROOT', self.root), project.locked():
            sibling = stacks.catalog_root('another')
            with stacks.scope('another'), project.locked():
                self.assertIsNone(project.current(self.apps))
                self.assertTrue((sibling/'.mediabox.lock').is_file())
                with patch.object(engine,'run',return_value='') as run:
                    with self.assertRaisesRegex(ValueError,'approved'):
                        engine.Stack(self.env,self.apps).call('ps')
                    run.assert_not_called()
                    env=settings.defaults(sibling,'192.0.2.180','192.0.2.128/25')
                    env.update(MEDIABOX_SERVICES='jellyfin', MB_STORAGE='{}', COMPOSE_PROJECT_NAME='another')
                    engine.Stack(env,self.apps).call('ps')
                    argv=run.call_args.args[0]
                    self.assertEqual(argv[argv.index('--project-directory')+1],str(sibling))
                    self.assertEqual(argv[argv.index('-p')+1],'another')
            self.assertTrue((self.root/'.mediabox.lock').is_file())
            with self.assertRaises(ValueError):
                project.current(self.apps)

    def test_failed_addition_leaves_previous_project_running(self):
        controls={key:'{}' for key in engine.recovery.CONTROLS}
        for key,content in controls.items():
            (self.root/key).write_text(content)
        previous=Mock(ids=['jellyfin'], env=self.env)
        previous.model.return_value={'jellyfin':{}}
        candidate=Mock(ids=['jellyfin','prowlarr'],env=self.env)
        candidate.model.return_value={'jellyfin':{},'prowlarr':{}}
        locked=Mock(ids=candidate.ids)
        locked.call.side_effect=[RuntimeError('start failed'), '']
        with patch.object(engine,'check_project'), patch.object(engine,'mount_ids',return_value={}), \
             patch.object(engine,'Stack',side_effect=[candidate,previous,locked]), \
             patch.object(engine,'prepare_paths'), patch.object(engine,'verify_mounts'), \
             patch.object(engine,'snapshot') as snapshot, redirect_stderr(StringIO()), \
             self.assertRaisesRegex(RuntimeError,'start failed'):
            engine.deploy(self.env,self.apps,old=previous)
        snapshot.assert_not_called()
        previous.call.assert_not_called()
        locked.call.assert_called_with('rm','-s','-f','prowlarr')
        self.assertEqual(controls,{key:(self.root/key).read_text() for key in controls})

    def test_failed_replacement_recovers_previous_project(self):
        (self.root/'.mounts.json').write_text('{}')
        previous=Mock(ids=['jellyfin'], env=self.env)
        previous.model.return_value={'jellyfin':{}}
        candidate=Mock(ids=['jellyfin'],env=self.env)
        candidate.model.return_value={'jellyfin':{}}
        locked=Mock(ids=candidate.ids)
        locked.up.side_effect=RuntimeError('start failed')
        checkpoint=self.root/'backups'/'before'
        with patch.object(engine,'check_project'), patch.object(engine,'mount_ids',return_value={}), \
             patch.object(engine,'Stack',side_effect=[candidate,locked]), \
             patch.object(engine,'prepare_paths'), patch.object(engine,'verify_mounts') as verify, \
             patch.object(engine.recovery,'check_space'), \
             patch.object(engine.recovery,'restore') as restore, redirect_stderr(StringIO()), \
             patch.object(engine,'snapshot',return_value=checkpoint) as snapshot, \
             self.assertRaisesRegex(RuntimeError,'start failed'):
            engine.deploy(self.env,self.apps,old=previous)
        snapshot.assert_called_once_with(previous,restart=False,automatic=True)
        locked.call.assert_called_once_with('down')
        restore.assert_called_once_with(self.root,checkpoint)
        verify.assert_called_once_with(previous)
        previous.up.assert_called_once_with()

    def test_abort_on_snapshot_error(self):
        s=Mock(env=self.env,helpers=set())
        s.call.side_effect=['jellyfin\n','','']
        with patch.object(engine.recovery,'backup',side_effect=ValueError('disk full')), \
             patch.object(engine,'verify_mounts'),self.assertRaisesRegex(ValueError,'disk full'):
            engine.snapshot(s)
        s.call.assert_called_with('start','jellyfin')

    def test_project_mismatch(self):
        with patch.object(engine,'run',side_effect=['id','/different/root']), self.assertRaises(ValueError):
            engine.check_project(self.env)

    def test_no_false_ready(self):
        stack=engine.Stack(self.env,self.apps)
        with patch.object(stack,'call',return_value=''),self.assertRaisesRegex(ValueError,'Missing running'):
            stack.up()

