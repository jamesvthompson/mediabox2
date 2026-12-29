"""Installation and guidance checks without a Docker daemon."""
from argparse import Namespace
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lib'))
import engine
import mediabox
import settings


class Setup(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.apps = settings.catalog()
        self.lan = {'192.0.2.33':'192.0.2.0/24'}
        self.env = settings.defaults(self.root, *next(iter(self.lan.items())))
        self.args = Namespace(action='plan', yes=False, ip=None, gpu=None, media_root=None)

    def configure(self,*ids):
        with patch.object(mediabox,'ROOT',self.root), patch.object(mediabox,'addresses',return_value=self.lan):
            mediabox.configure(self.env,list(ids),self.apps,self.args,review=True)

    def test_plan_all_apps_does_not_ask(self):
        with patch('mediabox.pick',side_effect=AssertionError), patch('getpass.getpass',side_effect=AssertionError):
            for name in self.apps:
                with self.subTest(app=name):
                    self.configure(*settings.resolve([name],self.apps))
        self.assertFalse(list(self.root.iterdir()))

    def test_library_detection(self):
        for folder in ('TVShows','Movies','MP3'):
            (self.root/folder).mkdir()
        self.args.media_root = self.root
        self.configure('plex')
        for key, folder in [('TVDIR','TVShows'),('MOVIEDIR','Movies'),('MUSICDIR','MP3'),('DLDIR','downloads')]:
            self.assertEqual(Path(self.env[key]), self.root/folder)
        self.assertFalse((self.root/'downloads').exists())
        (self.root/'tv').mkdir()
        with self.assertRaisesRegex(ValueError,'Multiple tv'):
            self.configure('plex')
        for bad in ('/','relative','/home/../subfolder'):
            with self.assertRaises(ValueError):
                mediabox.library_paths(bad)

    def test_multi_interface(self):
        self.lan['192.0.2.34']='192.0.2.0/24'
        self.args.action='install'
        self.args.yes=True
        with self.assertRaisesRegex(ValueError,'--ip'):
            self.configure('plex')
        self.args.ip='192.0.2.34'
        self.configure('plex')
        self.assertEqual(self.env['IP_ADDRESS'],self.args.ip)

    def test_reuse_speedtest(self):
        self.args.action='install'
        self.args.yes=True
        self.configure('speedtest')
        key=self.env.pop('SPEEDTEST_KEY')
        data=self.root/'speedtest/current'
        data.mkdir(parents=True)
        (data/'db').write_bytes(b'fixture')
        with patch('sys.stdin.isatty',return_value=False), self.assertRaisesRegex(ValueError,'Retained'):
            self.configure('speedtest')
        with patch('sys.stdin.isatty',return_value=True), patch('getpass.getpass',return_value=key):
            self.configure('speedtest')
        self.assertEqual(self.env['SPEEDTEST_KEY'],key)

    def test_all_services_have_a_destination(self):
        output=StringIO()
        with redirect_stdout(output):
            mediabox.show_links(self.env,list(self.apps),self.apps)
        rows = {line.split()[0]:line for line in output.getvalue().splitlines()}
        self.assertEqual(set(rows),set(self.apps))
        for name,meta in self.apps.items():
            raw=(settings.ROOT/'modules'/f'{name}.yml').read_text()
            if '127.0.0.1:' in raw:
                self.assertIn('127.0.0.1:'+meta['port'],rows[name])
                self.assertIn('server only',rows[name])
            elif meta['port']:
                self.assertIn(self.env['IP_ADDRESS'],rows[name])
        self.assertIn('https://127.0.0.1:9443',rows['portainer'])
        self.assertIn('https://127.0.0.1:3000',rows['sqlitebrowser'])
        self.assertIn('/filebrowser/',rows['filebrowser'])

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

