"""Mediabox HTTPS edge. No Docker, application directories or shell commands."""
from collections import deque
import hashlib
import http.client
import http.server
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import socket
import ssl
import tempfile
import threading
import time
from urllib.parse import urlsplit

COOKIE = '__Host-mediabox'
MAX_AGE = 8 * 3600
IDLE = 30 * 60
MAX_REQUEST = 64 * 1024
MAX_RESPONSE = 2 * 1024 * 1024
ASSETS = {
    '/': ('index.html', 'text/html'),
    '/index.html': ('index.html', 'text/html'),
    '/app.js': ('app.js', 'application/javascript'),
    '/style.css': ('style.css', 'text/css'),
    '/lake.webp': ('lake.webp', 'image/webp'),
}
POLICY = ("default-src 'none'; script-src 'self'; style-src 'self'; "
          "img-src 'self' data:; font-src 'self'; connect-src 'self'; "
          "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


class Rejected(Exception):
    def __init__(self, status, reason):
        self.status = status
        self.reason = reason
        super().__init__(reason)


def check(ok, status, reason):
    if not ok:
        raise Rejected(status, reason)


def matches(a, b):
    return isinstance(a, str) and secrets.compare_digest(a.encode(), b.encode())


def password_key(password, salt):
    return hashlib.pbkdf2_hmac('sha256', password.encode(), bytes.fromhex(salt), 600_000).hex()


def password_record(password):
    check(isinstance(password, str) and 12 <= len(password) <= 256
          and password.isprintable() and password.strip(), 400,
          'Use a password with 12 to 256 printable characters.')
    salt = secrets.token_hex(16)
    return {'salt': salt, 'hash': password_key(password, salt)}


def verify(password, record):
    return (record and isinstance(password, str) and len(password) <= 256
            and matches(password_key(password, record['salt']), record['hash']))


def save_json(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, mode='w', delete=False) as f:
        tmp = Path(f.name)
        try:
            json.dump(data, f)
            f.flush()
            os.fsync(f.fileno())
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


class Access:
    """One web process. Only password hashes persist across worker or web restarts."""
    def __init__(self, folder):
        self.database = folder / 'auth.json'
        self.pairing = folder / 'pairing'
        self.credentials = {}
        if self.database.is_symlink():
            raise ValueError('Check the web credentials file. Links are not supported.')
        if self.database.exists():
            self.credentials = json.loads(self.database.read_bytes())
            if not self.credentials.get('admin', {}).get('hash'):
                raise ValueError('Invalid web credentials file')
            # Covers a restart after an interrupted pairing.
            self.pairing.unlink(missing_ok=True)
        self.lock = threading.RLock()
        self.sessions = {}
        self.failures = deque()

    def session(self, token):
        with self.lock:
            now = time.monotonic()
            for key, item in list(self.sessions.items()):
                if now - item['issued'] >= MAX_AGE or now - item['last'] >= IDLE:
                    del self.sessions[key]
            user = self.sessions.get(token)
            if user:
                user['last'] = now
            return {'role': user['role'] if user else None,
                    'paired': bool(self.credentials),
                    'household': bool(self.credentials.get('household')),
                    'csrf': user['csrf'] if user else ''}

    def issue(self, old, role):
        self.sessions.pop(old, None)
        if len(self.sessions) >= 128:
            del self.sessions[next(iter(self.sessions))]
        new = secrets.token_urlsafe(32)
        now = time.monotonic()
        self.sessions[new] = dict(role=role, csrf=secrets.token_urlsafe(32),
                                  issued=now, last=now)
        return new

    def attempt(self, source):
        now = time.monotonic()
        while self.failures and now - self.failures[0][0] >= 60:
            self.failures.popleft()
        check(len(self.failures) < 64 and sum(ip == source for _, ip in self.failures) < 8,
              429, 'Too many attempts. Wait a minute and try again.')
        self.failures.append((now, source))

    def change(self, action, data, source, old, csrf):
        with self.lock:
            check(type(data) is dict, 400, 'Expected a JSON object.')
            if action not in ('pair', 'login'):
                current = self.session(old)
                check(current['role'], 401, 'Sign in again.')
                check(matches(csrf, current['csrf']), 403, 'Refresh the page and try again.')
                if action == 'logout':
                    del self.sessions[old]
                    return None
                check(current['role'] == 'admin', 403, 'Administrator access required.')
            password = data.get('password')
            role = 'admin'
            self.attempt(source)
            if action == 'pair':
                check(not self.credentials, 409, 'Already paired. Sign in instead.')
                check(self.pairing.is_file() and not self.pairing.is_symlink(),
                      503, 'No pairing code available. Check the installer.')
                code = self.pairing.read_text().strip()
                check(code and matches(data.get('code'), code), 403, 'Check your pairing code.')
                updated = {'admin': password_record(password)}
                save_json(self.database, updated)
                self.credentials = updated
                self.pairing.unlink(missing_ok=True)
            elif action == 'login':
                role = data.get('role')
                check(role in ('admin', 'household')
                      and verify(password, self.credentials.get(role)), 401,
                      'Check your access type and password.')
            else:
                check(verify(data.get('current'), self.credentials['admin']), 403,
                      'Check the current administrator password.')
                updated = self.credentials.copy()
                distinct = 'Choose different passwords for administrator and household access.'
                if action == 'household':
                    if password == '':
                        updated.pop('household', None)
                    else:
                        check(not matches(password, data['current']), 400, distinct)
                        updated['household'] = password_record(password)
                elif action == 'password':
                    check(not verify(password, self.credentials.get('household')), 400, distinct)
                    updated['admin'] = password_record(password)
                else:
                    raise Rejected(404, 'Unknown operation.')
                save_json(self.database, updated)
                self.credentials = updated
                # Revoke all sessions when changing administrator credentials and
                # revoke household access immediately on removal or rotation.
                self.sessions = {k:v for k,v in self.sessions.items()
                                 if action == 'household' and v['role'] == 'admin'}
            self.failures.pop()
            return self.issue(old, role)


def decode_object(raw):
    def object_of(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError
        return obj
    obj = json.loads(raw.decode('utf-8'), object_pairs_hook=object_of)
    if not isinstance(obj, dict):
        raise ValueError
    # Check non-finite numbers and invalid Unicode before forwarding.
    encode(obj)
    return obj


def encode(data):
    return json.dumps(data, allow_nan=False, ensure_ascii=False, separators=(',', ':')).encode()


class WorkerConnection(http.client.HTTPConnection):
    def __init__(self, path):
        super().__init__('localhost', timeout=90)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


def proxy(sock, method, path, role, data):
    conn = WorkerConnection(sock)
    try:
        # Only pass the authenticated role. Never forward cookies, browser
        # headers, credentials for the web account or CORS headers.
        conn.request(method, path, encode(data) if method == 'POST' else None,
                     {'Content-Type':'application/json','X-Mediabox-Role':role})
        reply = conn.getresponse()
        raw = reply.read(MAX_RESPONSE + 1)
        check(len(raw) <= MAX_RESPONSE and (200 <= reply.status < 300 or
              400 <= reply.status < 600), 502, 'Unexpected manager response.')
        return reply.status, decode_object(raw)
    except (OSError, http.client.HTTPException, ValueError, RecursionError):
        raise Rejected(503, 'The management worker is unavailable. Check the worker container.') from None
    finally:
        conn.close()


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        # Browsing paths and request values are private.
        pass

    def send_error(self, code, message=None, explain=None):
        self.json(code, {'error':'Unsupported HTTP request.'})

    def send(self, code, content, mime, cookie=False):
        self.close_connection = True
        self.send_response_only(code)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(content)))
        self.send_header('Connection', 'close')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','same-origin')
        self.send_header('Permissions-Policy','camera=(), microphone=(), geolocation=()')
        self.send_header('Content-Security-Policy', POLICY)
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        if cookie is not False:
            self.send_header('Set-Cookie', f'{COOKIE}={cookie or ""}; Path=/; Secure; '
                             f'HttpOnly; SameSite=Strict; Max-Age={MAX_AGE if cookie else 0}')
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(content)

    def json(self, code, obj, cookie=False):
        self.send(code, encode(obj), 'application/json; charset=utf-8', cookie)

    def body(self):
        length = self.headers.get('Content-Length', '')
        check(not self.headers.get_all('Transfer-Encoding')
              and len(self.headers.get_all('Content-Length', [])) == 1
              and re.fullmatch(r'[0-9]{1,9}', length), 400, 'Specify request size.')
        # Drain normal POST data even on errors to avoid resetting the TLS
        # connection before the client receives its error response.
        raw = self.rfile.read(min(int(length), MAX_REQUEST + 1))
        check(int(length) <= MAX_REQUEST, 413, 'Request too large.')
        check(self.headers.get_content_type() == 'application/json', 415, 'Send JSON.')
        try:
            check(len(raw) == int(length), 400, 'Incomplete request.')
            return decode_object(raw)
        except (ValueError, RecursionError):
            raise Rejected(400, 'Invalid JSON object.') from None

    def token(self):
        for item in self.headers.get('Cookie', '').split(';'):
            key, _, value = item.strip().partition('=')
            if key == COOKIE:
                return value
        return ''

    def route(self):
        server = self.server
        host = self.headers.get('Host', '').lower()
        post = self.command == 'POST'
        data = self.body() if post else None
        check(len(self.headers.get_all('Host', [])) == 1, 400, 'Invalid host.')
        if not post and self.path == '/api/health' and host in (server.host, '127.0.0.1:8443'):
            return self.json(200, {'ok':True})
        check(host == server.host, 403, 'Open the address shown by the installer.')
        origins = self.headers.get_all('Origin', [])
        if post or origins:
            check(origins == ['https://' + host], 403, 'Use the same HTTPS address.')
        path = urlsplit(self.path)
        check(not (path.scheme or path.netloc or path.fragment)
              and self.path.startswith('/') and len(self.path) <= 8192, 400, 'Invalid path.')
        if not post:
            if path.path in ASSETS:
                name, mime = ASSETS[path.path]
                if not mime.startswith('image/'):
                    mime += '; charset=utf-8'
                return self.send(200, (server.site / name).read_bytes(), mime)
            if re.fullmatch(r'/icons/[A-Za-z0-9_.-]+\.png', path.path):
                file = server.icons / path.path[7:]
                check(file.is_file() and not file.is_symlink(), 404, 'Missing icon.')
                return self.send(200, file.read_bytes(), 'image/png')
        check(self.path.isascii() and (path.path in ('/api/browse','/api/state','/api/releases','/api/recovery','/api/diagnostics','/api/plex') or not path.query),
              400, 'Unexpected query.')
        access = server.access
        token = self.token()
        session = access.session(token)
        if not post and path.path == '/api/session':
            return self.json(200, session)
        csrf = self.headers.get('X-CSRF', '')
        if post and path.path in ('/api/pair','/api/login','/api/logout','/api/password','/api/household'):
            new = access.change(path.path[5:], data, self.client_address[0], token, csrf)
            return self.json(200, access.session(new), new)

        allowed = ('/api/plan','/api/apply','/api/action') if post else ('/api/state','/api/browse','/api/regions','/api/stacks','/api/releases','/api/recovery','/api/diagnostics','/api/plex')
        check(path.path in allowed, 404, 'Unknown path.')
        check(session['role'], 401, 'Sign in again.')
        check(session['role'] == 'admin' or path.path == '/api/state', 403,
              'Administrator access required.')
        if post:
            check(matches(csrf, session['csrf']), 403, 'Refresh the page and try again.')
        code, obj = proxy(server.worker, self.command, self.path, session['role'], data)
        self.json(code, obj)

    def do_GET(self):
        try:
            self.route()
        except Rejected as e:
            self.json(e.status, {'error':e.reason})
        except (ValueError, RecursionError):
            self.json(400, {'error':'Invalid request.'})
        except Exception:
            self.json(500, {'error':'The web service could not complete the request.'})

    do_POST = do_GET


class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 32

    def __init__(self, bind, host, state=Path('/state'), site=Path('/site'),
                 icons=Path('/icons'), worker='/run/mediabox/worker.sock'):
        self.access = Access(state)
        self.site, self.icons, self.worker, self.host = site, icons, worker, host
        self.slots = threading.BoundedSemaphore(24)
        self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.tls.minimum_version = ssl.TLSVersion.TLSv1_2
        self.tls.load_cert_chain(state/'cert.pem', state/'key.pem')
        super().__init__(bind, Handler)

    def finish_request(self, request, addr):
        # Negotiate TLS in the worker thread, keeping accept() responsive.
        request.settimeout(10)
        with self.tls.wrap_socket(request, server_side=True) as tls:
            super().finish_request(tls, addr)

    def process_request(self, request, addr):
        if not self.slots.acquire(blocking=False):
            return self.shutdown_request(request)
        try:
            super().process_request(request, addr)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request, addr):
        try:
            super().process_request_thread(request, addr)
        finally:
            self.slots.release()

    def handle_error(self, request, addr):
        pass  # e.g. an abandoned TLS handshake, never print request contents


if __name__ == '__main__':
    os.umask(0o077)
    address = str(ipaddress.IPv4Address(os.environ['MB_HOST']))
    port = int(os.environ.get('MB_PORT', '8443'))
    endpoint = address if port == 443 else f'{address}:{port}'
    with Server(('0.0.0.0',8443), endpoint) as server:
        server.serve_forever()
