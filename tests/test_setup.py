"""Test catalog guidance, retained credentials and port checks without a Docker daemon."""
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'lib'))
import engine
import project
import settings
import worker


class Setup(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.apps = settings.catalog()
        self.env = settings.defaults(self.root, '192.0.2.33', '192.0.2.0/24')
        self.env['MB_STORAGE'] = '{}'
        root = patch.object(worker, 'ROOT', self.root)
        root.start()
        self.addCleanup(root.stop)

    def configure(self, *ids):
        self.env['MEDIABOX_SERVICES'] = ' '.join(ids)
        project.finish_config(self.env, ids, self.apps, self.root, 'install')

    def test_reuse_speedtest(self):
        self.configure('speedtest')
        key = self.env.pop('SPEEDTEST_KEY')
        data = self.root/'speedtest/current'
        data.mkdir(parents=True)
        (data/'db').write_bytes(b'fixture')
        row = worker.application('speedtest', self.env, {})
        self.assertIn('SPEEDTEST_KEY', row['requires'])
        with self.assertRaisesRegex(ValueError, 'Retained'):
            self.configure('speedtest')
        self.env['SPEEDTEST_KEY'] = key
        self.configure('speedtest')
        self.assertEqual(self.env['SPEEDTEST_KEY'], key)
        self.assertNotIn('SPEEDTEST_KEY', worker.application('speedtest', self.env, {})['requires'])

    def test_application_destinations(self):
        for name, meta in self.apps.items():
            row = worker.application(name, self.env, {})
            with self.subTest(name=name):
                if meta['port'] and f"'127.0.0.1:{meta['port']}:" in (settings.SOURCE/'modules'/f'{name}.yml').read_text():
                    self.assertIn('127.0.0.1:'+meta['port'], row['url'])
                    self.assertTrue(row['local'])
                    self.assertFalse(row['shareable'])
                elif meta['port']:
                    self.assertIn(self.env['IP_ADDRESS'], row['url'])
        for name, url in (('portainer', 'https://127.0.0.1:9443'),
                          ('sqlitebrowser', 'https://127.0.0.1:3000'),
                          ('filebrowser', '/filebrowser/')):
            self.assertIn(url, worker.application(name, self.env, {})['url'])

    def test_busy_ports(self):
        for protocol, kind in [('tcp',socket.SOCK_STREAM),('udp',socket.SOCK_DGRAM)]:
            with socket.socket(socket.AF_INET,kind) as sock:
                sock.bind(('127.0.0.1',0))
                ip,port=sock.getsockname()
                model={'fixture':{'ports':[dict(host_ip=ip,published=str(port),protocol=protocol)]}}
                with self.assertRaisesRegex(ValueError,'already in use'):
                    engine.check_ports(model)
                engine.check_ports(model,model)
            engine.check_ports(model)

    def test_optional_media_tools(self):
        for name, port, hint in [('watchstate', 8087, 'one-way'), ('profilarr', 6868, 'Sonarr or Radarr')]:
            with self.subTest(name=name):
                self.configure(name)
                row = worker.application(name, self.env, {})
                self.assertEqual(row['url'], f"http://{self.env['IP_ADDRESS']}:{port}")
                self.assertEqual(row['published'], [f'lan:{port}/tcp'])
                self.assertEqual(row['depends'], [])
                self.assertEqual(row['requires'], [])
                self.assertEqual(row['folderKeys'], [])
                self.assertFalse(row['shareable'])
                self.assertIn(hint, row['tip'])

    def test_tdarr_worker_setup(self):
        self.assertIn('TDARR_ADMIN_PASS', worker.application('tdarr-node', self.env, {})['requires'])
        self.env['TDARR_ADMIN_PASS'] = 'fixture-only'
        self.configure('tdarr-node', 'tdarr')
        secret = self.env['TDARR_API_KEY']
        self.assertRegex(secret, r'^tapi_[a-f0-9]{48}$')
        self.assertNotEqual(secret, self.env['TDARR_ADMIN_PASS'])
        self.configure('tdarr-node', 'tdarr')
        self.assertEqual(secret, self.env['TDARR_API_KEY'])
        self.configure('tdarr')
        self.assertNotIn('TDARR_API_KEY', self.env)
        self.assertNotIn('TDARR_ADMIN_PASS', self.env)
