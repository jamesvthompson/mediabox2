"""Fault injection without a Docker host or user credentials."""
import argparse
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lib'))
import engine
import settings
import mediabox


class Core(unittest.TestCase):
    def setUp(self):
        self.apps=settings.catalog()
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.env=settings.defaults(self.root,'192.0.2.180','192.0.2.128/25')
        self.env['MEDIABOX_SERVICES']='jellyfin'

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
        with self.assertRaises(ValueError):
            settings.resolve(['homer','dashy'],self.apps)
        with self.assertRaises(ValueError):
            settings.resolve(['seerr','overseerr'],self.apps)

    def test_presets(self):
        for tier,size in [('essential',1),('standard',5),('family',6)]:
            for player in ['jellyfin','plex','emby']:
                for client in settings.CLIENTS:
                    ids=settings.preset(tier,player,client)
                    self.assertEqual(size,len(ids))
                    self.assertEqual(ids,settings.resolve(ids,self.apps))
                    self.assertTrue(all('risk' not in self.apps[s] for s in ids))

    def test_interface_mask(self):
        with patch.object(settings.subprocess,'run',return_value=Mock(returncode=0,stdout=json.dumps(
                [{'ifname':'eth0','addr_info':[{'scope':'global','local':'192.0.2.180','prefixlen':25}]}]))):
            self.assertEqual(settings.addresses(),{'192.0.2.180':'192.0.2.128/25'})

    def test_missing_external_disk(self):
        with patch.object(settings.subprocess,'check_output',return_value=json.dumps(
                {'filesystems':[{'target':'/','source':'root'}]})), self.assertRaisesRegex(ValueError,'Mount'):
            settings.mount_ids({**self.env,'DLDIR':'/media/not-mounted-here/test'})

    def test_swapped_device(self):
        for path in settings.PATHS:
            Path(self.env[path]).mkdir(parents=True)
        state=settings.mount_ids(self.env,root=self.root)
        state['TVDIR'][3]='other'
        with self.assertRaisesRegex(ValueError,'Storage changed'):
            settings.mount_ids(self.env,state,root=self.root)

    def test_missing_fragment(self):
        with patch.object(engine,'ROOT',self.root), self.assertRaisesRegex(ValueError,'Missing'):
            engine.Stack(self.env,self.apps)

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

    def test_failed_down_preserves_files(self):
        for f in engine.recovery.CONTROLS:
            (self.root/f).write_text('sentinel')
        old=Mock()
        old.ids=['jellyfin']
        old.call.side_effect=RuntimeError('down failed')
        with patch.object(mediabox,'ROOT',self.root),patch.object(mediabox,'current',return_value=old), \
             patch.object(engine,'local_docker'),patch.object(engine,'check_project'), \
             patch.object(engine.recovery,'check_space'), \
             patch.object(engine,'snapshot'),patch.object(os,'geteuid',return_value=1000):
            with self.assertRaisesRegex(RuntimeError,'down failed'):
                mediabox.operate(argparse.Namespace(action='reset',yes=True,items=[]),self.apps)
        for f in engine.recovery.CONTROLS:
            self.assertEqual((self.root/f).read_text(),'sentinel')

    def test_cancel(self):
        with patch.object(mediabox,'pick',return_value='cancel'),self.assertRaises(mediabox.Cancel):
            mediabox.edit(['jellyfin'],self.apps)

    def test_abort_on_snapshot_error(self):
        s=Mock(env={})
        s.call.side_effect=['jellyfin\n','','']
        with patch.object(engine.recovery,'backup',side_effect=ValueError('disk full')),self.assertRaises(ValueError):
            engine.snapshot(s)
        s.call.assert_called_with('start','jellyfin')

    def test_project_mismatch(self):
        with patch.object(engine,'run',side_effect=['id','/different/root']), self.assertRaises(ValueError):
            engine.check_project(self.env)

    def test_no_false_ready(self):
        stack=engine.Stack(self.env,self.apps)
        with patch.object(stack,'call',return_value=''),self.assertRaisesRegex(ValueError,'Missing running'):
            stack.up()

