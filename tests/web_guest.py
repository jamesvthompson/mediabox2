"""Exercise the shipped HTTPS API in the disposable Ubuntu guest of web_fresh.sh."""
import http.client
import json
import os
from pathlib import Path
import secrets
import ssl
import subprocess
import sys
import time

ROOT = Path.home() / 'mediabox-web'
MEDIA = Path('/mnt/media-test')
PATHS = {'MOVIEDIR': str(MEDIA/'Movies'), 'TVDIR': str(MEDIA/'TVShows'), 'MUSICDIR': str(MEDIA/'MP3')}
ADMIN = Path.home() / '.ci-admin'
PLAYER = Path.home() / '.ci-playback'


def wait_for(probe, label, seconds=180):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            result = probe()
            if result:
                return result
        except (ConnectionError, TimeoutError, http.client.HTTPException):
            pass
        time.sleep(2)
    raise TimeoutError(f'Timed out waiting for {label}')


class Manager:
    def __init__(self):
        self.host = json.loads((ROOT/'installation.json').read_text())['host']
        self.context = ssl.create_default_context(cafile=str(ROOT/'web/cert.pem'))
        self.headers = {'Content-Type': 'application/json', 'Origin': f'https://{self.host}:8443'}

    def request(self, endpoint, body=None, expected=(200, 201, 202)):
        client = http.client.HTTPSConnection(self.host, 8443, timeout=30, context=self.context)
        try:
            data = None if body is None else json.dumps(body)
            client.request('GET' if data is None else 'POST', '/api/'+endpoint, data, self.headers)
            reply = client.getresponse()
            result = json.loads(reply.read())
            assert reply.status in expected, (endpoint, reply.status, result.get('error'))
            if cookie := reply.getheader('Set-Cookie'):
                self.headers['Cookie'] = cookie.partition(';')[0]
                self.headers['X-CSRF'] = result['csrf']
            return result
        finally:
            client.close()

    def state(self):
        return self.request('state')

    def job(self, endpoint, body, failure=False):
        submitted = self.request(endpoint, body, (200, 201, 202, 400, 409, 422) if failure else (200, 201, 202))
        if failure and 'error' in submitted:
            return submitted['error']

        def completed():
            for job in self.state()['jobs']:
                if job['id'] == submitted['id'] and job['status'] not in ('queued', 'running'):
                    return job
            return None

        job = wait_for(completed, body.get('action', endpoint), 600)
        assert job['status'] == ('failed' if failure else 'success'), (
            endpoint, job['status'], job.get('message'))
        return ' '.join([job.get('message', ''), job.get('output', '')])


def secret(path):
    password = secrets.token_urlsafe(32)
    with path.open('x') as file:
        file.write(password)
    return password


def jellyfin(host, path, auth='', body=None, video=False):
    client = http.client.HTTPConnection(host, 8096, timeout=20)
    try:
        client.request('GET' if body is None else 'POST', path,
                       None if body is None else json.dumps(body),
                       {'Authorization': auth, 'Content-Type': 'application/json'})
        reply = client.getresponse()
        data = reply.read()
        if not auth and reply.status == 503:
            return None
        assert reply.status in (200, 204, 206), (path, reply.status)
        return data if video else json.loads(data) if data else None
    finally:
        client.close()


def check_playback(host, first):
    info = wait_for(lambda: jellyfin(host, '/System/Info/Public'), 'Jellyfin')
    assert info['StartupWizardCompleted']
    auth = 'MediaBrowser Client="Mediabox", Device="VM", DeviceId="ci-vm", Version="1.0"'
    login = jellyfin(host, '/Users/AuthenticateByName', auth,
                     {'Username': 'MediaboxFixture', 'Pw': PLAYER.read_text()})
    auth += ', Token="' + login['AccessToken'] + '"'
    if first:
        jellyfin(host, '/Library/Refresh', auth, {})
    query = '/Items?Recursive=true&IncludeItemTypes=Movie&UserId=' + login['User']['Id']
    items = wait_for(lambda: jellyfin(host, query, auth)['Items'], 'Jellyfin library scan')
    data = jellyfin(host, '/Videos/'+items[0]['Id']+'/stream.mp4?Static=true', auth, video=True)
    assert data == (MEDIA/'Movies/Mediabox Fixture (2026).mp4').read_bytes()
    print('Authenticated and streamed the original clip byte-for-byte')


def install(api):
    pairing = ROOT/'web/pairing'
    assert not api.request('session')['paired']
    assert pairing.stat().st_mode & 0o077 == 0
    admin = api.request('pair', {'code': pairing.read_text().strip(), 'password': secret(ADMIN)})
    assert admin['role'] == 'admin' and not pairing.exists()
    state = api.state()
    assert not state['installed']
    assert set(PATHS.values()) <= set(api.request('browse?path=/mnt/media-test')['folders'])
    config = state['config']
    config.update(services=['jellyfin'], gpu='none', enabledPaths=list(PATHS))
    config['paths'].update(PATHS)
    plan = api.request('plan', {'config': config, 'secrets': {}, 'legacy': '', 'update': []})
    assert plan['add'] == ['jellyfin'] and not plan['remove'] and not api.state()['installed']
    api.job('apply', {'id': plan['id']})
    print('Paired over verified HTTPS and provisioned Jellyfin from the reviewed plan')
    wait_for(lambda: api.state()['jellyfinNew'], 'first-run setup')
    password = secret(PLAYER)
    api.job('action', {'action': 'jellyfin', 'username': 'MediaboxFixture',
                       'password': password, 'libraries': ['movies'], 'localOnly': True})
    public = json.dumps(api.state())
    assert password not in public and ADMIN.read_text() not in public
    api.request('logout', {})
    api.request('state', expected=(401,))


def missing(api):
    assert not MEDIA.is_mount()
    reason = api.job('action', {'action': 'start'}, failure=True)
    assert any(term in reason.lower() for term in ('mount', 'storage', 'disk', '/mnt/media-test')), reason
    assert not any(MEDIA.iterdir())
    running = subprocess.check_output(['sudo', '-n', 'docker', 'ps', '-q', '--filter',
                                      'label=com.docker.compose.service=jellyfin'])
    assert not running.strip()
    print('Missing disk blocked startup and left the unmounted folder empty')


def main(stage):
    assert stage in ('install', 'reboot', 'missing', 'recovered')
    assert os.getuid() != 0 and Path('/var/lib/cloud/data/instance-id').read_text().strip() == 'mediabox-web-test'
    os.umask(0o077)
    api = Manager()
    wait_for(lambda: api.request('health')['ok'], 'HTTPS manager')
    if stage == 'install':
        install(api)
    session = api.request('login', {'role': 'admin', 'password': ADMIN.read_text()})
    assert session['role'] == 'admin'
    def ready():
        result = api.request('state', expected=(200, 503))
        if 'config' in result and not any(j['status'] in ('running', 'queued') for j in result['jobs']):
            return result

    state = wait_for(ready, 'management worker and reboot checks', 240)
    assert state['installed'] and state['project'] == 'mediabox-media'
    config = state['config']
    assert config['services'] == ['jellyfin'] and PATHS.items() <= config['paths'].items()
    if stage == 'missing':
        missing(api)
        return
    assert MEDIA.is_mount() and (MEDIA/'Movies/existing.txt').read_text() == 'keep media\n'
    assert (ROOT/'appdata/jellyfin').is_dir()
    check_playback(api.host, stage == 'install')
    if stage == 'recovered':
        ADMIN.unlink()


if __name__ == '__main__':
    main(sys.argv[1])
