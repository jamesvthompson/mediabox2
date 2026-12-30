"""Check the actual bootstrap output without touching Docker or host data."""
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch


INIT = Path(__file__).resolve().parents[1] / 'manager/init.py'
BASE = '/home/media/mediabox-web'
LEGACY = '/srv/old/mediabox'
PROJECT = '/srv/projects/other'
HOST = '192.168.1.20'


class ManagementPolicy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)

        # Redirect the container's installation mount to a private directory.
        def mounted_path(path):
            return cls.root if path == '/install' else Path(path)

        argv = [str(INIT), '--base', BASE, '--host', HOST, '--port', '9443',
                '--version', 'a'*16, '--gid', '998', '--machine', 'fixture',
                '--legacy', LEGACY, '--storage', LEGACY+'/content',
                '--project', PROJECT, '--device', '/dev/dri']
        original = os.umask(0o022)
        try:
            with patch.object(sys, 'argv', argv), patch('pathlib.Path', mounted_path), \
                    patch('os.getuid', return_value=1100), patch('os.getgid', return_value=1101):
                runpy.run_path(str(INIT))
        finally:
            os.umask(original)
        cls.compose = (cls.root/'compose.yaml').read_text()
        cls.services = json.loads(cls.compose)['services']

    def test_credentials_are_private_and_absent_from_compose(self):
        for folder in ('web', 'worker', 'ipc', 'appdata'):
            self.assertEqual((self.root/folder).stat().st_mode & 0o777, 0o700)
        for filename in ('installation.json', 'compose.yaml', 'web/pairing', 'web/key.pem'):
            self.assertEqual((self.root/filename).stat().st_mode & 0o777, 0o600)
        code = (self.root/'web/pairing').read_text().strip()
        self.assertRegex(code, r'^[0-9a-f]{24}$')
        self.assertFalse(code in self.compose)
        self.assertNotIn('PRIVATE KEY', self.compose)

    def test_both_services_run_as_the_installer_with_reduced_privileges(self):
        self.assertEqual(set(self.services), {'web', 'worker'})
        for name, service in self.services.items():
            with self.subTest(name=name):
                self.assertEqual(service['user'], '1100:1101')
                self.assertTrue(service['read_only'])
                self.assertFalse(service.get('privileged'))
                self.assertFalse(service.get('cap_add'))
                self.assertEqual(service['cap_drop'], ['ALL'])
                self.assertIn('no-new-privileges:true', service['security_opt'])
                self.assertEqual(service['pull_policy'], 'never')
                for mount in service['volumes']:
                    self.assertFalse(mount['bind']['create_host_path'])

    def test_web_only_has_tls_private_state_and_worker_ipc(self):
        web = self.services['web']
        self.assertEqual(web['ports'], [HOST+':9443:8443'])
        self.assertNotEqual(web.get('network_mode'), 'host')
        self.assertFalse(web.get('group_add'))
        self.assertEqual(web['environment'], {'MB_HOST':HOST, 'MB_PORT':'9443'})
        self.assertCountEqual([(m['source'],m['target']) for m in web['volumes']],
                              [(BASE+'/web','/state'), (BASE+'/ipc','/run/mediabox')])

    def test_worker_only_writes_approved_locations(self):
        worker = self.services['worker']
        self.assertFalse(worker.get('ports'))
        self.assertEqual(worker['group_add'], ['998'])
        writable = [m['source'] for m in worker['volumes'] if not m['read_only']]
        self.assertCountEqual(writable, [BASE+'/worker', BASE+'/ipc', BASE+'/appdata',
                                         '/var/run/docker.sock', LEGACY+'/content'])
        readonly = {m['source'] for m in worker['volumes'] if m['read_only']}
        self.assertTrue({LEGACY, PROJECT, '/dev/dri'}.issubset(readonly))
        self.assertNotIn(BASE+'/web', readonly)
