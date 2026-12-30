"""Exercise the Docker-free HTTPS edge against an isolated Unix-socket worker."""
import contextlib
import http.client
import http.server
import io
import json
from pathlib import Path
import socket
import socketserver
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from webserver import server as edge


class Fixture(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_GET(self):
        body = self.rfile.read(int(self.headers.get('Content-Length', '0')))
        self.server.calls.append((self.command, self.path, dict(self.headers), body))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({'role':self.headers['X-Mediabox-Role']}).encode())

    do_POST = do_GET


class Web(unittest.TestCase):
    admin = 'test generated password'
    other = 'a valid other password'
    code = 'temporary-code-from-bootstrap'

    @classmethod
    def setUpClass(cls):
        files = tempfile.TemporaryDirectory()
        cls.addClassCleanup(files.cleanup)
        cls.home = Path(files.name)
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1',
                        '-subj','/CN=localhost','-addext','subjectAltName=IP:127.0.0.1',
                        '-keyout',str(cls.home/'key.pem'),'-out',str(cls.home/'cert.pem')],
                       check=True, capture_output=True)
        cls.context = ssl.create_default_context(cafile=str(cls.home/'cert.pem'))
        (cls.home/'index.html').write_text('<main>test</main>')
        (cls.home/'movie.png').write_bytes(b'fixture')
        (cls.home/'lake.webp').write_bytes(b'lake')
        worker = str(cls.home/'app.sock')
        try:
            cls.backend = socketserver.UnixStreamServer(worker,Fixture)
        except PermissionError:
            # Restricted local test environments may prohibit AF_UNIX. Keep the
            # HTTP protocol tests live over loopback there. CI uses AF_UNIX.
            cls.backend = socketserver.TCPServer(('127.0.0.1',0),Fixture)
            def connect(sock):
                if sock.path != worker:
                    raise FileNotFoundError
                sock.sock=socket.create_connection(cls.backend.server_address,timeout=3)
            override=patch.object(edge.WorkerConnection,'connect',connect)
            override.start()
            cls.addClassCleanup(override.stop)
        cls.backend.calls = []
        cls.web = edge.Server(('127.0.0.1',0),'',cls.home,cls.home,cls.home,worker)
        cls.port = cls.web.server_address[1]
        cls.web.host = '127.0.0.1:'+str(cls.port)
        for srv in (cls.web, cls.backend):
            t=threading.Thread(target=srv.serve_forever,kwargs={'poll_interval':0.02},daemon=True)
            t.start()
            cls.addClassCleanup(srv.server_close)
            cls.addClassCleanup(srv.shutdown)

    def setUp(self):
        (self.home/'auth.json').unlink(missing_ok=True)
        (self.home/'pairing').write_text(self.code)
        self.web.access = edge.Access(self.home)
        self.backend.calls.clear()
        self.cookie = ''
        self.csrf = ''

    def req(self,path, data=None, expected=200, **headers):
        conn = http.client.HTTPSConnection('127.0.0.1',self.port,context=self.context,timeout=8)
        hdr={'Cookie':self.cookie, 'X-CSRF':self.csrf,'Origin':'https://'+self.web.host,
             'Content-Type':'application/json',**headers}
        body=data if isinstance(data, bytes) or data is None else json.dumps(data).encode()
        try:
            conn.request('POST' if data is not None else 'GET',path,body,headers=hdr)
            response = conn.getresponse()
            content = response.read()
            self.assertEqual(response.status,expected,(path,response.status))
            self.assertEqual(response.getheader('Cache-Control'),'no-store')
            self.assertEqual(response.getheader('Referrer-Policy'),'same-origin')
            self.assertEqual(response.getheader('Permissions-Policy'),'camera=(), microphone=(), geolocation=()')
            if not response.getheader('Content-Type').startswith('application/json'):
                self.assertIn("frame-ancestors 'none'",response.getheader('Content-Security-Policy'))
                return content
            value=json.loads(content)
            if expected>=400:
                self.assertEqual(set(value),{'error'})
            self.assertNotIn(self.admin.encode(),content)
            if response.getheader('Set-Cookie'):
                cookie=response.getheader('Set-Cookie')
                for marker in ('SameSite=Strict','HttpOnly','Secure','Path=/','__Host-'):
                    self.assertIn(marker,cookie)
                self.cookie=cookie.split(';')[0]
                self.csrf=value['csrf']
            return value
        finally:
            conn.close()

    def pair(self):
        value=self.req('/api/pair',{'code':self.code,'password':self.admin})
        self.assertEqual(value['role'],'admin')
        self.assertTrue(value['paired'])
        self.assertTrue(value['csrf'])

    def test_initial_session_and_assets(self):
        self.assertFalse(self.req('/api/session')['paired'])
        self.assertTrue(self.req('/api/health')['ok'])
        self.assertIn(b'test',self.req('/'))
        self.assertEqual(self.req('/icons/movie.png'),b'fixture')
        self.assertEqual(self.req('/lake.webp'), b'lake')
        self.req('/icons/../auth.json',expected=404)
        self.req('/api/state',expected=401)
        self.req('/api/stacks',expected=401)
        self.req('/api/releases?apps=plex',expected=401)
        self.req('/api/action',{},401)
        self.assertEqual(self.backend.calls,[])

    def test_pair_only_once_and_restart(self):
        self.req('/api/pair',{'code':'wrong','password':self.admin},403)
        self.req('/api/pair',{'code':self.code,'password':'short'},400)
        self.pair()
        self.assertFalse((self.home/'pairing').exists())
        db=self.home/'auth.json'
        self.assertNotIn(self.admin,db.read_text())
        self.assertEqual(db.stat().st_mode&0o777,0o600)
        self.web.access=edge.Access(self.home)
        self.req('/api/state',expected=401)
        self.req('/api/pair',{'code':self.code,'password':self.admin},409)
        self.req('/api/login',{'role':'admin','password':'wrong'},401)
        self.req('/api/login',{'role':'admin','password':self.admin})
        self.assertEqual(self.req('/api/state')['role'],'admin')

    def test_origin_and_csrf(self):
        self.req('/api/pair',{'code':self.code,'password':self.admin},403,
                 Origin='https://example.invalid')
        self.req('/api/session',expected=403,Host='example.invalid')
        self.pair()
        self.req('/api/action',{},403,**{'X-CSRF':'wrong'})
        self.req('/api/password',{'current':self.admin,'password':self.other},403,Origin='null')
        self.req('/api/logout',{},403,**{'X-CSRF':''})
        self.req('/api/plan',{},403,Origin='http://'+self.web.host)
        self.req('/api/unhandled',{},404)
        self.assertEqual(self.backend.calls,[])
        self.assertEqual(self.req('/api/state')['role'],'admin')

    def test_credentials_cannot_be_redirected(self):
        with tempfile.TemporaryDirectory() as folder:
            directory=Path(folder)
            (directory/'auth.json').symlink_to(directory/'missing')
            with self.assertRaisesRegex(ValueError,'Links'):
                edge.Access(directory)

    def test_passwords_must_be_distinct_in_both_directions(self):
        self.pair()
        admin=(self.cookie,self.csrf)
        result=self.req('/api/household',{'current':self.admin,'password':self.admin},400)
        self.assertIn('different passwords', result['error'])
        self.assertFalse(self.req('/api/session')['household'])
        self.assertEqual((self.cookie,self.csrf),admin)
        self.req('/api/household',{'current':self.admin,'password':self.other})
        db=(self.home/'auth.json').read_bytes()
        admin=(self.cookie,self.csrf)
        self.cookie=''
        self.req('/api/login',{'role':'household','password':self.other})
        guest=self.cookie
        self.cookie,self.csrf=admin
        result=self.req('/api/password',{'current':self.admin,'password':self.other},400)
        self.assertIn('different passwords',result['error'])
        self.assertEqual((self.home/'auth.json').read_bytes(),db)
        self.assertEqual(self.req('/api/session')['role'],'admin')
        self.assertEqual(self.req('/api/session',Cookie=guest)['role'],'household')
        self.assertEqual(self.backend.calls,[])

    def test_role_filter_and_revocation(self):
        self.pair()
        self.req('/api/household',{'current':'wrong','password':self.other},403)
        reply=self.req('/api/household',{'current':self.admin,'password':self.other})
        self.assertTrue(reply['household'])
        administrator=(self.cookie,self.csrf)
        self.cookie=''
        self.req('/api/login',{'role':'household','password':self.other})
        guest=(self.cookie,self.csrf)
        result=self.req('/api/state',**{'X-Mediabox-Role':'admin'})
        self.assertEqual(result['role'],'household')
        self.req('/api/plan',{},403)
        self.req('/api/apply',{},403)
        self.req('/api/action',{},403)
        self.req('/api/browse?path=/tmp',expected=403)
        self.req('/api/diagnostics',expected=403)
        self.req('/api/recovery',expected=403)
        self.req('/api/regions',expected=403)
        self.req('/api/stacks',expected=403)
        self.req('/api/releases?apps=jellyfin',expected=403)
        self.req('/api/password',{'current':self.admin,'password':self.other},403)
        self.assertEqual(len(self.backend.calls),1)
        self.cookie,self.csrf=administrator
        reply=self.req('/api/household',{'current':self.admin,'password':''})
        self.assertFalse(reply['household'])
        self.cookie,self.csrf=guest
        self.req('/api/state',expected=401)
        self.req('/api/login',{'role':'household','password':self.other},401)

    def test_password_change_and_expiration(self):
        self.pair()
        first=self.cookie
        self.cookie=''
        self.req('/api/login',{'role':'admin','password':self.admin})
        self.req('/api/password',{'current':self.admin,'password':self.other})
        self.req('/api/state',expected=401,Cookie=first)
        current=self.cookie
        self.req('/api/logout',{})
        self.req('/api/state',expected=401,Cookie=current)
        self.req('/api/login',{'role':'admin','password':self.admin},401)
        self.req('/api/login',{'role':'admin','password':self.other})
        for row in self.web.access.sessions.values():
            row['last']-=edge.IDLE+1
        self.req('/api/state',expected=401)

    def test_worker_and_privacy(self):
        with contextlib.redirect_stderr(io.StringIO()) as errors:
            self.pair()
            path='/api/browse?path=%2Fmnt%2FMy%20Media'
            self.req(path)
            self.req('/api/apply',{'plan':'preview'})
            self.req('/api/stacks')
            self.req('/api/state?stack=own-project')
            self.assertEqual([row[1] for row in self.backend.calls[2:]], ['/api/stacks','/api/state?stack=own-project'])
            self.assertEqual(self.backend.calls[0][1],path)
            for method, url, headers, body in self.backend.calls:
                self.assertEqual(headers['X-Mediabox-Role'],'admin')
                self.assertNotIn('Cookie',headers)
                self.assertNotIn('X-CSRF',headers)
            self.assertEqual(json.loads(self.backend.calls[1][3]),{'plan':'preview'})
            with patch.object(self.web,'worker',str(self.home/'absent')):
                self.req('/api/state',expected=503)
            self.assertEqual(errors.getvalue(),'')

    def test_malformed_inputs(self):
        self.req('/api/login',b'{"role":"guest","role":"admin"}',400)
        self.req('/api/login',b'{"password":NaN}',400)
        self.req('/api/login',b'[]',400)
        self.req('/api/login',b'['*1100,400)
        self.req('/api/login',{'text':1},415,**{'Content-Type':'text/plain'})
        self.req('/api/login',b' '*65537,413)
        self.assertEqual(self.backend.calls,[])

    def test_rate_limit(self):
        for _ in range(8):
            self.req('/api/pair',{'code':'bad-code','password':self.admin},403)
        self.req('/api/pair',{'code':self.code,'password':self.admin},429)
        self.assertFalse((self.home/'auth.json').exists())
