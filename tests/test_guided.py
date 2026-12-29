"""First-run safety and operator checks on disposable local directories."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lib'))
import benchmark
import engine
import first_run
import mediabox
import settings
import storage


class Guided(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name)
        self.env=settings.defaults(self.root,'192.0.2.40','192.0.2.0/24')
        self.env['MEDIABOX_SERVICES']='jellyfin'

    def test_first_steps_cover_catalog(self):
        self.assertEqual(set(first_run.TIPS),set(settings.catalog()))

    def test_already_configured(self):
        with patch.object(first_run.Jellyfin,'ready',return_value=True), \
             patch.object(first_run.getpass,'getpass',side_effect=AssertionError), redirect_stdout(StringIO()):
            first_run.guide('127.0.0.1',Mock(side_effect=AssertionError),Mock(side_effect=AssertionError))
        api=first_run.Jellyfin('127.0.0.1')
        api.request=Mock(return_value={'StartupWizardCompleted':True})
        with self.assertRaisesRegex(ValueError,'already configured'):
            api.create('admin','unrecorded',['movies'])
        api.request.assert_called_once_with('/System/Info/Public')

    def test_cancel_before_creating(self):
        for passwords,consent in [(['one','two'],'y'),(['one','one'],'n')]:
            with patch.object(first_run.Jellyfin,'ready',return_value=False), \
                 patch.object(first_run.Jellyfin,'create',side_effect=AssertionError), \
                 patch.object(first_run.getpass,'getpass',side_effect=passwords),redirect_stdout(StringIO()):
                args=('127.0.0.1',Mock(side_effect=['create','all','auto']),Mock(side_effect=['user',consent]))
                if passwords[0]!=passwords[1]:
                    with self.assertRaisesRegex(ValueError,'match'):
                        first_run.guide(*args)
                else:
                    first_run.guide(*args)

    def test_token_discarded_if_adding_library_fails(self):
        api=first_run.Jellyfin('127.0.0.1')
        original=api.auth
        api.request=Mock(side_effect=[{'StartupWizardCompleted':False},{},{},None,None,
                        {'AccessToken':'test-token'},ValueError('library rejected'),None])
        with self.assertRaisesRegex(ValueError,'library rejected'):
            api.create('test','fake',['movies'])
        self.assertEqual(api.auth,original)
        api.request.assert_called_with('/Sessions/Logout',{})

    def test_custom_multiple_drives(self):
        first,second=self.root/'a',self.root/'b'
        for path in (first/'TV',first/'TVShows',first/'Movies',second/'MP3'):
            path.mkdir(parents=True)
        def drives(identities):
            identities.update({str(first):'disk-1',str(second):'disk-2'})
            return dict(identities)
        picks=Mock(side_effect=['custom','keep',str(first),str(first),str(second),'keep'])
        def ask(label,default):
            if 'TV' in label:
                self.assertFalse(default)
                return str(first/'TVShows')
            return default
        with patch.object(storage,'drives',side_effect=drives),redirect_stdout(StringIO()):
            selected=storage.choose(self.env,True,picks,ask,mediabox.library_paths)
        self.assertEqual(self.env['MOVIEDIR'],str(first/'Movies'))
        self.assertEqual(self.env['TVDIR'],str(first/'TVShows'))
        self.assertEqual(self.env['MUSICDIR'],str(second/'MP3'))
        self.assertEqual(selected['MUSICDIR'],[str(second),'disk-2'])
        self.assertNotIn('DLDIR',selected)

    def test_backup_waits_for_health(self):
        stack=engine.Stack(self.env,settings.catalog())
        starting={'Service':'jellyfin','State':'running','Health':'starting'}
        healthy={**starting,'Health':'healthy'}
        with patch.object(stack,'call',side_effect=['jellyfin','', '',
             json.dumps([starting]),json.dumps(healthy)]) as cmd, \
             patch.object(engine.recovery,'backup',return_value='snapshot'), \
             patch.object(engine.time,'sleep') as sleep, redirect_stdout(StringIO()):
            engine.snapshot(stack)
        sleep.assert_called_once()
        cmd.assert_called_with('ps','--all','--format','json','jellyfin',capture=True)

    def test_health_timeout(self):
        stack=engine.Stack(self.env,settings.catalog())
        with patch.object(stack,'call',return_value='[]'), \
             patch.object(engine.time,'monotonic',side_effect=[0,181]), \
             self.assertRaisesRegex(ValueError,'jellyfin'):
            stack.wait_started(['jellyfin'])

    def test_mount_lost_during_pull(self):
        with patch.object(engine,'ROOT',self.root),patch.object(engine,'Stack'), \
             patch.object(engine,'check_ports'),patch.object(engine,'check_project'), \
             patch.object(engine,'check_hardware'),patch.object(engine,'prepare_paths') as prepare, \
             patch.object(engine,'mount_ids',side_effect=[{'disk':'original'},{'disk':'other'}]):
            with self.assertRaisesRegex(ValueError,'Storage changed'):
                engine.deploy(self.env,{})
            prepare.assert_not_called()

    def test_vpn_restore_checks_snapshot(self):
        with patch.object(engine,'run') as run,patch.object(Path,'exists',return_value=True):
            engine.check_hardware(self.env,['delugevpn'],profile_root=self.root)
        self.assertEqual(run.call_args.args[0][-1],str(self.root/'delugevpn/config/openvpn'))

    def test_benchmark_rejects_unrelated_containers(self):
        with patch.object(benchmark.subprocess,'check_output',return_value='{"ID":"stranger"}'):
            with self.assertRaisesRegex(ValueError,'different container'):
                benchmark.sample({'mine':'jellyfin'},[])
        self.assertEqual(benchmark.mib('1.5GiB'),1536)
        self.assertEqual(benchmark.mib('1024KiB'),1)

    def test_benchmark_private_and_bounded(self):
        stack=Mock(ids=['jellyfin'],env={**self.env,'PIAPASS':'not-for-output'})
        stack.model.return_value={'jellyfin':{'ports':[dict(published=8096,host_ip=self.env['IP_ADDRESS'])]}}
        with patch.object(benchmark,'ROOT',self.root), \
             patch.object(benchmark,'addresses',return_value={'192.0.2.40':'192.0.2.0/24'}), \
             patch.object(benchmark.subprocess,'check_output',return_value='abc jellyfin'), \
             patch.object(benchmark,'sample',side_effect=[
                 {'jellyfin':dict(cpu=1,memory=32,tcp=None)},
                 {'jellyfin':dict(cpu=3,memory=36,tcp=1.5)}]),redirect_stdout(StringIO()):
            for n in (0,11):
                with self.assertRaises(ValueError):
                    benchmark.collect(stack,{},n)
            result=benchmark.collect(stack,{'jellyfin':{'port':'8096'}},2)
        path=self.root/'.benchmark.json'
        self.assertEqual(path.stat().st_mode & 0o777,0o600)
        self.assertNotIn('not-for-output',path.read_text())
        self.assertEqual(json.loads(path.read_text()),result)
        self.assertEqual(result['apps']['jellyfin'],dict(cpu_pct=2,memory_mib=34,peak_mib=36,tcp_ms=1.5,tcp_samples=1))

