"""Test routing and failure handling with fake hardware. Real drivers need a GPU host."""
import contextlib
import io
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lib'))
import engine
import hardware
import settings


class Hardware(unittest.TestCase):
    def setUp(self):
        self.env = settings.defaults(settings.ROOT, '192.0.2.1', '192.0.2.0/24')
        self.env.update(MEDIABOX_SERVICES='plex jellyfin emby')
        self.apps = settings.catalog()

    def test_defaults_and_legacy_selection(self):
        self.env.pop('JELLYFIN_GPU',None)
        old = engine.Stack(self.env,self.apps)
        self.assertEqual([f.stem for f in old.files],['compose.base','plex','jellyfin','emby'])
        self.assertFalse(old.gpu)
        self.env['PLEX_GPU']='nvidia'
        result=engine.Stack(self.env,self.apps)
        self.assertEqual([f.stem for f in result.files],
                         ['compose.base','plex','plex-nvidia-gpu','jellyfin','emby'])
        self.assertFalse(any(key.endswith('-gpu') for key in self.apps))
        for key in ('PLEX_GPU','JELLYFIN_GPU'):
            with self.assertRaisesRegex(ValueError,'Invalid'):
                engine.Stack({**self.env,key:'../outside'},self.apps)

    def test_render_vendor_and_group(self):
        devices={'intel':('/dev/dri/renderD129','120'), 'amd':('/dev/dri/renderD130','121')}
        self.env.update(PLEX_GPU='intel',JELLYFIN_GPU='amd')
        with patch.object(hardware,'devices',return_value=devices):
            candidate=engine.Stack(self.env,self.apps)
        self.assertEqual(candidate.gpu['PLEX_RENDER_DEVICE'], devices['intel'][0])
        self.assertEqual(candidate.gpu['JELLYFIN_RENDER_GID'], devices['amd'][1])
        self.assertNotIn('EMBY_RENDER_DEVICE',candidate.gpu)
        self.assertEqual([f.stem for f in candidate.files if f.stem.endswith('-gpu')],
                         ['plex-vaapi-gpu','jellyfin-vaapi-gpu'])

    def test_device_detection(self):
        names=['renderD128','renderD129','renderD130','renderD131','renderDabc']
        def paths(self,pattern):
            return [Path('/dev/dri')/name for name in names] if pattern=='renderD*' else []
        with patch.object(Path,'glob',paths), patch.object(Path,'is_char_device',return_value=True), \
             patch.object(Path,'read_text',side_effect=['0x1002\n','0x8086\n','0xffff\n',OSError()]), \
             patch.object(Path,'stat',return_value=Mock(st_gid=122)):
            self.assertEqual(hardware.devices(),{'amd':('/dev/dri/renderD128','122'),
                                                  'intel':('/dev/dri/renderD129','122')})

    def test_missing_gpu_or_runtime(self):
        with patch.object(hardware,'available',return_value=('nvidia',)):
            with self.assertRaisesRegex(ValueError,'AMD'):
                engine.check_hardware({'JELLYFIN_GPU':'amd'},['jellyfin'])
            with patch.object(engine,'run',return_value='{}'),self.assertRaisesRegex(ValueError,'Toolkit'):
                engine.check_hardware({'PLEX_GPU':'nvidia'},['plex'])
            with patch.object(engine,'run',return_value='{"nvidia":{}}'):
                engine.check_hardware({'PLEX_GPU':'nvidia'},['plex'])

    def test_encoder_commands_and_no_fallback(self):
        stack=Mock(ids=['jellyfin'])
        stack.call.return_value='a'*64
        success=Mock(returncode=0,stdout=(b'G'+b'x'*187)*6)
        for mode in hardware.MODES:
            stack.env={'JELLYFIN_GPU':mode}
            with self.subTest(mode=mode), patch.object(hardware,'available',return_value=(mode,)), \
                 patch.object(hardware,'devices',return_value={mode:('/dev/dri/renderD129','122')}), \
                 patch.object(subprocess,'run',return_value=success) as run, contextlib.redirect_stdout(io.StringIO()):
                hardware.check(stack)
                cmd=run.call_args.args[0]
                self.assertIn(hardware.ENCODERS[mode],cmd)
                self.assertEqual('/dev/dri/renderD129' in cmd,mode in ('intel','amd'))
                self.assertNotIn('libx264',cmd if mode!='none' else [])
                self.assertEqual(cmd[-1],'pipe:1')
                self.assertTrue(run.call_args.kwargs['input'])
                self.assertEqual(run.call_count,1)

    def test_invalid_or_failed_encode(self):
        stack=Mock(ids=['plex'],env={'PLEX_GPU':'none'})
        stack.call.return_value='a'*64
        with self.assertRaisesRegex(ValueError,'configured'):
            hardware.check(stack,'nvidia')
        with patch.object(subprocess,'run',return_value=Mock(returncode=0,stdout=b'garbage',stderr=b'')) as run, \
             self.assertRaisesRegex(ValueError,'failed'):
            hardware.check(stack,'none')
        self.assertIn('plex',run.call_args.args[0])
        with patch.object(subprocess,'run',side_effect=subprocess.TimeoutExpired('encoder',45)), \
             self.assertRaisesRegex(ValueError,'timed out'):
            hardware.check(stack)
        stack.call.return_value=''
        with self.assertRaisesRegex(ValueError,'Start plex'):
            hardware.check(stack)
        stack.ids=['emby']
        with self.assertRaisesRegex(ValueError,'Plex or Jellyfin'):
            hardware.check(stack)
