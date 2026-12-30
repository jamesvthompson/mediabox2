"""Exercise the shipped HTTPS API in the disposable Ubuntu guest of web_fresh.sh."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import secrets
import shutil
import ssl
import subprocess
import sys
import time

ROOT = Path.home() / 'mediabox-web'
MEDIA = Path('/mnt/media-test')
PATHS = {'MOVIEDIR': str(MEDIA/'Movies'), 'TVDIR': str(MEDIA/'TVShows'), 'MUSICDIR': str(MEDIA/'MP3')}
ADMIN = Path.home() / '.ci-admin'
PLAYER = Path.home() / '.ci-playback'
OLD = Path.home() / 'old-media'
SONARR_KEY = Path.home() / '.ci-sonarr'
LEGACY_PATHS = dict(PATHS, DLDIR=str(MEDIA), MISCDIR=str(MEDIA/'misc'))


def legacy_files():
    # tom472/mediabox writes plain .env entries and a Compose file without a state marker.
    return {
        '.env': f'PUID={os.getuid()}\nPGID={os.getgid()}\nPMSTAG=public\nCIDR_ADDRESS=192.168.1.0/24\nPIAPASS=old-vpn-fixture\n'
                + ''.join(f'{key}={value}\n' for key, value in LEGACY_PATHS.items()),
        'docker-compose.yml': """services:
  sonarr:
    image: lscr.io/linuxserver/sonarr
    container_name: sonarr
    ports: ['127.0.0.1:18989:8989']
    environment:
      - PUID=${PUID}
      - PGID=${PGID}
    volumes:
      - './sonarr:/config'
      - '${DLDIR}/completed:/data/completed'
      - '${TVDIR}:/tv'
  radarr:
    image: lscr.io/linuxserver/radarr
    volumes:
      - './radarr:/config'
      - '${MOVIEDIR}:/movies'
  homer:
    image: b4bz/homer:latest
    volumes:
      - './homer:/www/assets'
""",
        'sonarr/marker': 'original TV settings',
        'sonarr/config.xml': ('<Config><InstanceName>Sonarr Legacy TV</InstanceName>'
                              f'<ApiKey>{SONARR_KEY.read_text()}</ApiKey></Config>\n'),
        'radarr/marker': 'unselected movie settings',
        'homer/config.yml': 'title: old-dashboard-fixture\n',
    }


def create_fixture():
    assert MEDIA.is_mount() and not ROOT.exists()
    OLD.mkdir()
    with SONARR_KEY.open('x') as key:
        key.write(secrets.token_hex(16))
    for name, value in legacy_files().items():
        path = OLD/name
        path.parent.mkdir(exist_ok=True)
        path.write_text(value)
    for subdir in ('misc', 'completed', 'incomplete'):
        (MEDIA/subdir).mkdir()
    (MEDIA/'TVShows/existing.txt').write_text('keep TV library')
    print('Prepared a stopped legacy project and separate media disk before installing Docker')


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


def check_playback(host, first, *, mark_played=False):
    info = wait_for(lambda: jellyfin(host, '/System/Info/Public'), 'Jellyfin')
    assert info['StartupWizardCompleted']
    auth = 'MediaBrowser Client="Mediabox", Device="VM", DeviceId="ci-vm", Version="1.0"'
    login = jellyfin(host, '/Users/AuthenticateByName', auth,
                     {'Username': 'MediaboxFixture', 'Pw': PLAYER.read_text()})
    auth += ', Token="' + login['AccessToken'] + '"'
    if first:
        jellyfin(host, '/Library/Refresh', auth, {})
    user = login['User']['Id']
    query = '/Items?Recursive=true&IncludeItemTypes=Movie&EnableUserData=true&UserId=' + user
    items = wait_for(lambda: jellyfin(host, query, auth)['Items'], 'Jellyfin library scan')
    movie = items[0]['Id']
    if mark_played:
        jellyfin(host, f'/Users/{user}/PlayedItems/{movie}', auth, {})
        items = jellyfin(host, query, auth)['Items']
        assert items[0]['UserData']['Played']
    data = jellyfin(host, '/Videos/'+movie+'/stream.mp4?Static=true', auth, video=True)
    assert data == (MEDIA/'Movies/Mediabox Fixture (2026).mp4').read_bytes()
    print('Authenticated and streamed the original clip byte-for-byte')
    return info['Id'], user, movie, items[0]['UserData']['Played']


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
    from datetime import datetime, timedelta, timezone
    when = (datetime.now(timezone.utc)+timedelta(seconds=80)).strftime('%H:%M')
    api.job('action', dict(action='backup-policy', frequency='daily', time=when, export=False))
    def scheduled():
        data = api.state()
        jobs = [j for j in data['jobs'] if j['action']=='scheduled-backup']
        if jobs and jobs[0]['status']=='failed':
            raise AssertionError('Scheduled backup failed')
        if jobs and jobs[0]['status']=='success' and data['backupPolicy']['lastSuccess']:
            return data
    backed = wait_for(scheduled, 'real scheduled backup', 180)
    assert any(b['automatic'] for b in backed['backups'])
    api.job('action', dict(action='backup-policy', frequency='off', time='03:00', export=False))
    assert not api.state()['backupPolicy']['next']
    print('Timed backup ran in the manager, verified its snapshot and resumed the stack')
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


def original_sonarr(*args):
    # Only run this known CI fixture. The production importer never runs legacy Compose.
    fixture = legacy_files()
    for path in ('.env', 'docker-compose.yml'):
        assert (OLD/path).read_text() == fixture[path]
    subprocess.run(['sudo', '-n', 'docker', 'compose', '-p', 'old-media', '-f',
                    str(OLD/'docker-compose.yml'), *args], cwd=OLD, check=True, timeout=240)


def sonarr(host, port, resource, data=None):
    client = http.client.HTTPConnection(host, port, timeout=5)
    try:
        client.request('GET' if data is None else 'POST', '/api/v3/'+resource,
                       None if data is None else json.dumps(data),
                       {'X-Api-Key': SONARR_KEY.read_text(), 'Content-Type': 'application/json'})
        reply = client.getresponse()
        body = reply.read()
        if reply.status in (502, 503) and data is None:
            return None
        assert reply.status in (200, 201), (resource, reply.status)
        return json.loads(body)
    finally:
        client.close()


def check_sonarr(host, port, seed=False):
    info = wait_for(lambda: sonarr(host,port,'system/status'), 'Sonarr with original key')
    assert info['instanceName'] == 'Sonarr Legacy TV'
    if seed:
        sonarr(host,port,'rootfolder',{'path':'/tv'})
        sonarr(host,port,'tag',{'label':'legacy-family'})
    assert [row['path'] for row in sonarr(host,port,'rootfolder')] == ['/tv']
    assert [row['label'] for row in sonarr(host,port,'tag')] == ['legacy-family']


def original_inventory():
    inventory = {}
    for path in OLD.rglob('*'):
        if path.is_symlink():
            inventory[path.relative_to(OLD)] = os.readlink(path)
        elif path.is_file():
            with path.open('rb') as source:
                inventory[path.relative_to(OLD)] = hashlib.file_digest(source, 'sha256').digest()
    return inventory


def import_legacy(api):
    name = 'imported-tv'
    destination = ROOT/'appdata/projects'/name
    # Seed a real database in the old project and prove that a live source is refused.
    original_sonarr('up', '-d', 'sonarr')
    try:
        check_sonarr('127.0.0.1', 18989, seed=True)
        live = api.request('state?stack='+name)
        assert 'stop' in live['legacyInfo']['issue'].lower()
        refused = api.request('plan', dict(stack=name, config=live['config'], legacy=str(OLD),
                                            legacyServices=['sonarr']), expected=(400,))
        assert 'stop' in refused['error'].lower() and not (destination/'sonarr').exists()
    finally:
        original_sonarr('stop', 'sonarr')
    assert (OLD/'sonarr/sonarr.db').stat().st_size > 0
    before = original_inventory()
    print('Refused live legacy project and preserved a stopped Sonarr database for import')
    state = api.request('state?stack='+name)
    info = state['legacyInfo']
    assert not state['installed'] and not info['issue']
    assert info['targets'] == ['sonarr', 'radarr'] and info['manual'] == ['homer']
    plan = api.request('plan', dict(stack=name, config=state['config'], legacy=str(OLD),
                                    legacyServices=['sonarr']))
    assert not plan.get('autoConnect')
    assert plan['add'] == ['sonarr']
    assert plan['paths'] == {key: LEGACY_PATHS[key] for key in ('DLDIR', 'TVDIR')}
    assert all(app in ' '.join(plan['warnings']) for app in ('radarr', 'homer'))
    assert not (destination/'sonarr').exists()
    api.job('apply', {'id': plan['id']})
    check_sonarr(api.host, 8989)
    installed = api.request('state?stack='+name)
    assert installed['installed'] and installed['project'] == name
    assert installed['config']['services'] == ['sonarr']
    assert installed['config']['paths'] == LEGACY_PATHS
    assert next(a for a in installed['apps'] if a['id'] == 'sonarr')['status'] == 'running'
    assert (destination/'sonarr/marker').read_text() == legacy_files()['sonarr/marker']
    assert not any((destination/app).exists() for app in ('radarr', 'homer'))
    for value in ('old-vpn-fixture', 'old-dashboard-fixture'):
        assert value not in json.dumps([state, plan, installed]) and value not in (destination/'.env').read_text()
    assert SONARR_KEY.read_text() not in json.dumps([state, plan, installed])
    assert original_inventory() == before
    assert (MEDIA/'TVShows/existing.txt').read_text() == 'keep TV library'
    assert api.state()['config']['services'] == ['jellyfin']
    print('Imported only Sonarr into a separate stack and verified source files, paths and isolation')
    # Exercise a return to the old project, keeping one writer at a time.
    api.job('action', dict(stack=name, action='stop'))
    assert original_inventory() == before
    original_sonarr('start', 'sonarr')
    try:
        check_sonarr('127.0.0.1', 18989)
    finally:
        original_sonarr('stop', 'sonarr')
    api.job('action', dict(stack=name, action='start'))
    check_sonarr(api.host, 8989)
    assert (MEDIA/'TVShows/existing.txt').read_text() == 'keep TV library'
    SONARR_KEY.unlink()
    print('Verified the original database after rollback and the imported stack after switching back')


def import_player(api):
    # Reuse only the disposable guest's populated, stopped server. Give the importer
    # an independent copy in the original project layout, with one movie watched.
    identity = check_playback(api.host, False, mark_played=True)
    api.job('action', dict(stack='my-stack', action='stop'))
    shutil.copytree(ROOT/'appdata/jellyfin', OLD/'jellyfin', symlinks=True)
    with (OLD/'docker-compose.yml').open('a') as compose:
        compose.write("""  jellyfin:
    image: jellyfin/jellyfin
    volumes:
      - './jellyfin:/config'
      - '${MOVIEDIR}:/media/movies:ro'
""")
    before = original_inventory()
    name = 'imported-movies'
    state = api.request('state?stack='+name)
    assert not state['installed'] and 'jellyfin' in state['legacyInfo']['targets']
    state['config']['enabledPaths'] = list(PATHS)
    plan = api.request('plan', dict(stack=name, config=state['config'], legacy=str(OLD),
                                   legacyServices=['jellyfin']))
    assert plan['add'] == ['jellyfin'] and plan['paths']['MOVIEDIR'] == PATHS['MOVIEDIR']
    api.job('apply', {'id': plan['id']})
    installed = api.request('state?stack='+name)
    assert installed['installed'] and not installed['jellyfinNew']
    assert installed['config']['services'] == ['jellyfin']
    assert check_playback(api.host, False) == identity
    assert original_inventory() == before
    assert PLAYER.read_text() not in json.dumps([state, plan, installed])
    print('Imported Jellyfin retained server, account, movie and watched status with source unchanged')


def main(stage):
    assert stage in ('fixture', 'install', 'reboot', 'missing', 'recovered')
    assert os.getuid() != 0 and Path('/var/lib/cloud/data/instance-id').read_text().strip() == 'mediabox-web-test'
    os.umask(0o077)
    if stage == 'fixture':
        create_fixture()
        return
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
    assert state['installed'] and state['project'] == 'my-stack'
    config = state['config']
    assert config['services'] == ['jellyfin'] and PATHS.items() <= config['paths'].items()
    if stage == 'missing':
        missing(api)
        return
    assert MEDIA.is_mount() and (MEDIA/'Movies/existing.txt').read_text() == 'keep media\n'
    assert (ROOT/'appdata/jellyfin').is_dir()
    check_playback(api.host, stage == 'install')
    if stage == 'recovered':
        import_legacy(api)
        import_player(api)
        ADMIN.unlink()


if __name__ == '__main__':
    main(sys.argv[1])
