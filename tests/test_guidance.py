"""Setup tasks, update scans, privacy boundaries and sustained readiness."""
import json
from pathlib import Path
import sys
import tempfile
from unittest import TestCase
from unittest.mock import patch, Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lib'))
sys.path.insert(0,str(Path(__file__).resolve().parent))
import guidance
import soak
import worker


class Setup(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_matching_automatic_links_retry_once_and_follow_app_selection(self):
        ids = ['radarr','prowlarr']
        with patch.object(guidance.integrations, 'connect',side_effect=[
                ['Review: initializing'],['OK: tested and registered','Next: add indexers']]) as call, \
                patch.object(guidance.time,'sleep') as sleep:
            guidance.connect(self.root,ids,{},True,True)
            self.assertEqual(call.call_count,2)
            sleep.assert_called_once_with(3)
        self.assertTrue(guidance.tasks(self.root,ids)['connections'])
        self.assertFalse(guidance.tasks(self.root,ids+['sonarr'])['connections'])
        guidance.record(self.root,ids,'radarr',True)
        self.assertTrue(guidance.tasks(self.root,ids)['radarr'])
        self.assertTrue(guidance.tasks(self.root,ids)['connections'])
        with self.assertRaises(ValueError):
            guidance.record(self.root,ids,'../fake',True)
        with self.assertRaises(ValueError):
            guidance.record(self.root,ids,'radarr','true')

    def test_credentials_needed_or_readiness_error_does_not_mark_complete(self):
        def message(apply):
            return guidance.integrations._register(lambda endpoint: [],'downloadclient','Nzbget',
                                                   'nzbget',{'password':None},apply)
        for apply in (False,True):
            status = message(apply)
            self.assertEqual(worker.public_output(status,[]),status)
        self.assertNotIn('private-example',worker.public_output('password=private-example',[]))
        with patch.object(guidance.integrations,'connect',return_value=[message(True)]):
            guidance.connect(self.root,['radarr'],{})
        self.assertFalse(guidance.tasks(self.root,['radarr'])['connections'])

    def test_backup_and_playback_steps_follow_this_stack(self):
        self.assertEqual(guidance.tasks(self.root,[]),{})
        self.assertEqual(guidance.tasks(self.root,['mealie']),{'mealie':False,'backups':False})
        with self.assertRaises(ValueError):
            guidance.record(self.root,['mealie'],'playback',True)
        ids = ['jellyfin','plex','radarr']
        for step in ('playback','connections','backups'):
            guidance.record(self.root,ids,step,True)
        saved = guidance.tasks(self.root,list(reversed(ids)))
        self.assertTrue(saved['playback'] and saved['connections'] and saved['backups'])
        self.assertTrue(guidance.tasks(self.root,ids+['mealie'])['playback'])
        self.assertFalse(guidance.tasks(self.root,ids+['emby'])['playback'])
        guidance.record(self.root,ids,'backups',False)
        self.assertFalse(guidance.tasks(self.root,ids)['backups'])
        self.assertTrue(guidance.tasks(self.root,ids)['playback'])
        tip = worker.first_run.setup_tip('duplicati',{})
        self.assertIn('/mediabox/latest',tip)
        self.assertNotIn('/source',tip)

    def test_scan_presents_helper_changes_to_owner_and_expires_with_image_lock(self):
        ids = ['paperless','paperless-db','syncthing']
        path = self.root/'.images.json'
        path.write_text(json.dumps({'services':{name:{'image':name+'@sha256:'+'a'*64} for name in ids}}))
        fresh = Mock()
        fresh.model.return_value = {name:dict(image=name) for name in ids}
        remote = dict(zip(ids,['sha256:'+'a'*64,'sha256:'+'b'*64,'']))
        with patch.object(guidance.engine,'Stack',return_value=fresh), \
                patch.object(guidance,'_remote_digest',side_effect=remote.get):
            guidance.scan(Mock(ids=ids,lock=path,env={}), worker.APPS)
        result=guidance.updates(self.root,ids)
        self.assertEqual(result['changed'], ['paperless'])
        self.assertEqual(result['unknown'], ['syncthing'])
        path.write_text('{}')
        self.assertFalse(guidance.updates(self.root,ids)['checked'])

    def test_report_contains_only_safe_fields_and_household_routes_are_denied(self):
        secret='do-not-include'
        job=dict(stack='my-stack',action='backup',status='failed',message=secret,output=secret)
        app=dict(id='jellyfin',selected=True,status='running',health='healthy',url=secret,tip=secret)
        data=dict(project='my-stack',installed=True,space=dict(free=5),apps=[app],issues=[secret],
                  alerts=[secret],backups=[secret],jobs=[job],backupPolicy=dict(lastError=secret),config=secret)
        self.assertNotIn(secret, json.dumps(guidance.diagnostics(data)))
        for route in ('diagnostics','recovery'):
            with self.assertRaisesRegex(ValueError,'Administrator'):
                worker.dispatch('GET','/api/'+route,'household',{})
        with self.assertRaisesRegex(ValueError,'Unknown action'):
            worker.dispatch('POST','/api/action','admin',dict(action='scheduled-backup'))

    def test_paused_apps_do_not_trigger_alerts(self):
        app=dict(id='jellyfin',name='Jellyfin',selected=True,status='stopped',health='')
        healthy=Mock(total=100*1024**3,free=10*1024**3)
        self.assertEqual(guidance.notices([app],{'jellyfin'},healthy,{},dict(changed=[]),None,{}),[])
        healthy.free=1
        warnings=guidance.notices([app],set(),healthy,dict(lastError='failed'),dict(changed=['plex']),
                                  dict(status='failed'),dict(prepared='next'))
        self.assertEqual(len(warnings),6)

    def test_soak_stops_on_health_and_restart_changes(self):
        for row in ('one running 1 unhealthy','one stopped 0 none'):
            with self.assertRaises(ValueError):
                soak.sample(['my-stack'],Mock(side_effect=['one',row]))
        with patch.object(soak,'sample',side_effect=[{'one':0},{'one':1}]), \
                patch.object(soak.time,'sleep'):
            with self.assertRaisesRegex(ValueError,'restart'):
                soak.monitor(['my-stack'],60,10)
