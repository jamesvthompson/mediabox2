"""Unit checks for the private API and storage failure boundaries."""
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch
import json
import sys
import tempfile
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lib'))
import worker
import engine
import settings


class Manager(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.env = settings.defaults(self.root,'192.168.1.20','192.168.1.0/24')
        self.env.update(MEDIABOX_SERVICES='jellyfin portainer',COMPOSE_PROJECT_NAME='my-stack',
                        MB_STORAGE='{}',MB_SHARED='["jellyfin","portainer"]',PIAPASS='fixture-only')
        self.old = Mock(env=self.env,ids=['jellyfin','portainer'])
        for target in (patch.object(worker,'ROOT',self.root),
                       patch.object(worker.stacks,'ROOT',self.root),
                       patch.object(worker.compose,'STORE',self.root/'state'),
                       patch.dict(worker.last_view,{},clear=True), patch.dict(worker.plans,{},clear=True),
                       patch.object(worker.project,'current',return_value=self.old),
                       patch.object(worker,'status',return_value={}),
                       patch.object(worker,'addresses',return_value={'192.168.1.20':'192.168.1.0/24'}),
                       patch.object(engine,'verify_mounts')):
            target.start()
            self.addCleanup(target.stop)

    def test_built_in_launcher_targets_are_catalog_lan_ports(self):
        for name, meta in worker.APPS.items():
            with self.subTest(name=name):
                row = worker.application(name, self.env, {})
                self.assertNotIn("fixture-only", json.dumps(row))
                self.assertEqual(row["icon"], meta.get("icon", ""))
                if meta.get("url"):
                    self.assertFalse(row["local"])
                    self.assertEqual(row["url"], meta["url"].replace("{host}", self.env["IP_ADDRESS"]))
                    self.assertIn(f"://{self.env['IP_ADDRESS']}:{meta['port']}", row["url"])
                    self.assertIn(f"lan:{meta['port']}/tcp", row["published"])
                else:
                    self.assertTrue(not row["url"] or row["local"])

    def test_shared_response(self):
        state = worker.dispatch('GET','/api/state','household',{})
        self.assertEqual({'installed','apps'},set(state))
        self.assertEqual(['jellyfin'],[s['id'] for s in state['apps']])
        self.assertNotIn('fixture-only',json.dumps(state))
        for path in ('/api/browse','/api/regions','/api/action','/api/apply','/api/stacks','/api/state?stack=private'):
            with self.assertRaises(ValueError):
                worker.dispatch('GET',path,'household',{})

    def test_preview_replacement_and_consumption_are_per_stack(self):
        expires = time.monotonic()+600
        first = dict(stack='first', expires=expires)
        second = dict(stack='second', expires=expires)
        worker.remember('expired', dict(stack='old', expires=0))
        worker.remember('first-plan', first)
        worker.remember('second-plan', second)
        worker.remember('new-plan', first)
        self.assertEqual(set(worker.plans), {'second-plan','new-plan'})
        with patch.object(worker,'submit') as submit:
            worker.dispatch('POST','/api/apply','admin',dict(id='new-plan',stack='second'))
            submit.assert_called_once_with('apply',first)
            with self.assertRaises(ValueError):
                worker.dispatch('POST','/api/apply','admin',dict(id='new-plan'))
            self.assertEqual(worker.plans, {'second-plan':second})
            worker.dispatch('POST','/api/action','admin',dict(stack='second',action='stop'))
            self.assertFalse(worker.plans)

    def test_busy_view_never_reuses_a_different_projects_cache(self):
        def fixture(household):
            return dict(installed=True,project=worker.stacks.selected())
        with patch.object(worker,'state',side_effect=fixture) as state, patch.object(worker,'busy') as busy:
            busy.is_set.return_value=False
            for name in ('one','two'):
                result=worker.dispatch('GET','/api/state?stack='+name,'admin',{})
                self.assertEqual(result['project'],name)
            busy.is_set.return_value=True
            cached=worker.dispatch('GET','/api/state?stack=one','admin',{})
            self.assertEqual(cached['project'],'one')
            self.assertEqual(state.call_count,2)
            self.assertEqual(worker.stacks.selected(),worker.stacks.DEFAULT)

    def test_poll_during_restore_uses_last_coherent_view(self):
        with patch.dict(worker.last_view,{'admin':{'apps':[], 'installed':True}}), \
             patch.object(worker,'jobs',[dict(status='running',action='restore')]), \
             patch.object(worker,'busy') as busy,patch.object(worker,'state') as state:
            busy.is_set.return_value=True
            view=worker.dispatch('GET','/api/state','admin',{})
            state.assert_not_called()
            self.assertTrue(view['installed'])
            self.assertEqual('restore',view['jobs'][0]['action'])
            worker.dispatch('GET','/api/state','household',{})
            state.assert_called_once_with(True)

    def test_transient_interface_with_missing_address(self):
        rows = [{},{'ifname':'eth0','addr_info':[{'scope':'global'},
                {'scope':'global','local':'192.168.1.4','prefixlen':24}]}]
        with patch.object(settings.subprocess,'run',return_value=Mock(returncode=0,stdout=json.dumps(rows))):
            self.assertEqual({'192.168.1.4':'192.168.1.0/24'},settings.addresses())

    def test_closed_routes(self):
        for method,role,path,obj in [('POST','admin','/api/action',dict(action='exec')),
              ('GET',None,'/api/state',{}),('POST','admin','/api/apply',{'id':'x'}),
              ('POST','admin','/api/plan',dict(config={},secrets={'PUID':'0'}))]:
            with self.assertRaises(ValueError):
                worker.dispatch(method,path,role,obj)

    def test_reject_draft_after_other_client_change(self):
        draft = worker.config(self.env)
        self.assertEqual(draft,worker.config(dict(reversed(list(self.env.items())))))
        draft['keep'] = 2
        self.env['MEDIABOX_SERVICES'] += ' prowlarr'
        with self.assertRaisesRegex(ValueError,'Reload the page'):
            worker.dispatch('POST','/api/plan','admin',dict(config=draft))
        self.assertNotIn('fixture-only',json.dumps(draft))
        self.assertNotEqual(draft['revision'],worker.config(self.env)['revision'])

    def test_media_collections_require_a_video_server(self):
        cfg = worker.config(self.env)
        with patch.object(worker.project,'current',return_value=None),patch.object(worker,'initial',return_value=self.env):
            for collection in ('essential','standard','family'):
                with self.subTest(collection=collection), self.assertRaisesRegex(ValueError,'Plex, Jellyfin or Emby'):
                    worker.review(dict(collection=collection,config=dict(cfg,services=['sonarr','navidrome'])))

    def test_cannot_remove_the_only_media_server_by_changing_collection(self):
        cfg = dict(worker.config(self.env),services=['portainer'])
        for collection in ('custom','monitoring'):
            with self.subTest(collection=collection), self.assertRaisesRegex(ValueError,'replacement'):
                worker.review(dict(config=cfg,collection=collection))

    def test_preview_shows_only_bind_paths_and_access(self):
        model = dict(jellyfin=dict(environment={'PRIVATE':'fixture-only'},volumes=[
            dict(type='bind',source='/srv/Films',target='/media/movies',read_only=True),
            dict(type='bind',source='/srv/config',target='/config'),
            dict(type='tmpfs',target='/tmp')]))
        self.assertEqual(worker.folder_access(model),[
            dict(app='jellyfin',source='/srv/Films',target='/media/movies',readonly=True),
            dict(app='jellyfin',source='/srv/config',target='/config',readonly=False)])

    def test_stale_plan(self):
        plan = dict(signature=worker.signature(),expires=time.monotonic()+120)
        (self.root/'.env').write_text('changed')
        with self.assertRaisesRegex(ValueError,'preview expired'):
            worker.apply(plan)

    def test_snapshot_mount_rechecked_even_on_error(self):
        for failure in (None,ValueError('interrupted')):
            self.old.call.reset_mock()
            self.old.call.return_value='jellyfin\n'
            engine.verify_mounts.side_effect=ValueError('disk missing')
            with patch.object(engine.recovery,'backup',side_effect=failure),self.assertRaisesRegex(ValueError,'disk missing'):
                engine.snapshot(self.old)
            self.assertFalse(any(c.args[0]=='start' for c in self.old.call.call_args_list))

    def test_one_retry_only_for_previously_running_clean_exit(self):
        stack = engine.Stack(self.env,worker.APPS)
        def row(state,code):
            return json.dumps(dict(Service='jellyfin',State=state,ExitCode=code))
        responses = [row('exited',0),row('exited',0),'',row('exited',0),
                     row('exited',0),row('running',0)]
        with patch.object(stack,'call',side_effect=responses) as call, patch.object(engine.time,'sleep'):
            stack.wait_started(['jellyfin'],after_backup=True)
        starts = [c.args for c in call.call_args_list if c.args[0]=='up']
        self.assertEqual(starts,[('up','-d','--no-deps','--no-recreate','jellyfin')])
        engine.verify_mounts.assert_called_once_with(stack)

    def test_failed_process_never_retried(self):
        stack = engine.Stack(self.env,worker.APPS)
        error = json.dumps(dict(Service='jellyfin',State='exited',ExitCode=1))
        with patch.object(stack,'call',return_value=error) as call,patch.object(engine.time,'sleep'), \
                patch.object(engine.time,'monotonic',side_effect=[0,1,2,181]),self.assertRaisesRegex(ValueError,'waiting'):
            stack.wait_started(['jellyfin'],after_backup=True)
        self.assertTrue(all(c.args[0]=='ps' for c in call.call_args_list))

    def test_recovery_path(self):
        for item in ('../old', '/root', '', 'auto-20261012-120000-12345678'):
            with self.assertRaises(ValueError):
                worker.restore({'snapshot':item})

    def test_sensitive_lines(self):
        result = worker.public_output('key fixture-only\nAPI_KEY=123\nPassword abc\nreadable\n',['fixture-only'])
        for value in ('fixture-only','123','abc'):
            self.assertNotIn(value,result)
        self.assertIn('readable',result)

    def test_stop_only(self):
        with patch.object(worker,'STOPPED',self.root/'stopped'),patch.object(engine,'check_project'):
            worker.action(dict(action='stop',app='jellyfin'))
            self.assertEqual(worker.stopped(),{'jellyfin'})
            self.old.call.assert_called_once_with('stop','jellyfin')
            engine.verify_mounts.assert_not_called()

