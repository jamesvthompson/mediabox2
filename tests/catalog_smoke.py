"""One fresh Ubuntu VM per service. Never use personal accounts or existing data."""
import http.client
import json
import os
from pathlib import Path
import ssl
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'lib'))
import settings
import engine

PATHS = {
    'plex': '/identity', 'jellyfin': '/System/Info/Public', 'emby': '/System/Info/Public',
    'seerr': '/api/v1/settings/public', 'sonarr': '/ping', 'radarr': '/ping',
    'prowlarr': '/ping', 'lidarr': '/ping', 'filebrowser': '/filebrowser/',
    'syncthing': '/rest/noauth/health',
    'minio': '/minio/health/live',
    'portainer': '/api/status', 'tdarr-node': '/', 'byparr': '/docs',
    'gotify': '/health', 'scrutiny': '/api/health', 'filebrowser-quantum': '/health',
    'immich': '/api/server/ping', 'tracearr': '/health',
}
POSTGRES = {'paperless', 'tracearr', 'immich'}
MARKER_APPS = POSTGRES | {'gotify', 'scrutiny', 'filebrowser-quantum', 'dispatcharr', 'unpackerr',
                         'paperless-office', 'syncthing', 'mealie', 'calibre-web-automated'}
DOCKER = ['docker']


def docker(*args):
    return subprocess.check_output([*DOCKER, *args], text=True, timeout=45).strip()


PROJECT = 'mediabox'  # Only the offline VPN fixture runs standalone.


def running():
    out = docker('ps','-a','--filter','label=com.docker.compose.project='+PROJECT,
                 '--format','{{.Label "com.docker.compose.service"}} {{.ID}}')
    return dict(row.split() for row in out.splitlines())


def postgres(db, sql):
    # Use the private service's own environment. Never put its password in the command.
    return docker('exec', running()[db+'-db'], 'sh', '-ec',
                  'export PGPASSWORD="$POSTGRES_PASSWORD"; '
                  'exec psql -X -qAt -v ON_ERROR_STOP=1 -h 127.0.0.1 '
                  '-U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "$1"', 'psql', sql)


def ready(app, model):
    ids = running()
    assert set(ids) == set(model), ids
    # The node shares the server network. Test its process as well as the UI.
    ui = {'tdarr-node': 'tdarr', 'paperless-office': 'paperless'}.get(app, app)
    ports = model[ui].get('ports', [])
    if not ports:
        assert app == 'watchtower'
        time.sleep(6)
    else:
        main_port = '9000' if app=='minio' else settings.catalog()[ui]['port']
        port = next(p for p in ports if str(p['published'])==main_port and p['protocol']=='tcp')
        host, number = port['host_ip'], int(port['published'])
        path = PATHS.get(app, '/')
        last = 'not yet listening'
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            if app in ('portainer', 'sqlitebrowser'):
                conn = http.client.HTTPSConnection(host,number,timeout=4,
                                                    context=ssl._create_unverified_context())
            else:
                conn = http.client.HTTPConnection(host,number,timeout=4)
            try:
                conn.request('GET', path)
                reply = conn.getresponse()
                last = reply.status
                if 200 <= reply.status < 400 or reply.status == 401:
                    print("HTTP", number, path, reply.status)
                    break
            except (OSError, http.client.HTTPException) as e:
                last = type(e).__name__
            finally:
                conn.close()
            time.sleep(2)
        else:
            raise TimeoutError(f'{app}: {number}{path} last response {last}')
    if app == 'paperless-office':
        # Test both internal endpoints from the consumer, without publishing them.
        docker('exec', ids['paperless'], 'python3', '-c', """
import json, os, time
from urllib.request import urlopen
assert os.environ['PAPERLESS_TIKA_ENABLED']=='1'
for key, path in [('PAPERLESS_TIKA_ENDPOINT','/version'),('PAPERLESS_TIKA_GOTENBERG_ENDPOINT','/health')]:
    for attempt in range(12):
        try:
            with urlopen(os.environ[key]+path,timeout=2) as response:
                body=response.read()
            if path == '/health':
                assert json.loads(body)['status']=='up'
            else:
                assert b'Tika' in body
            break
        except OSError:
            if attempt == 11:
                raise
            time.sleep(1)
""")
    for service, cid in ids.items():
        data = json.loads(docker('inspect', cid))[0]
        print("STATE",service,data['State']['Status'],'restarts',data['RestartCount'])
        assert data['State']['Running'] and not data['RestartCount']
        if service in ('watchtower','tdarr-node'):
            logs = subprocess.run([*DOCKER,'logs',cid],stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT,timeout=10).stdout.lower()
            if service == 'watchtower':
                assert b'schedul' in logs and b'level=fatal' not in logs
            else:
                deadline = time.monotonic()+110
                while time.monotonic()<deadline:
                    if docker('inspect','--format','{{.State.Health.Status}}',cid)=='healthy':
                        print('Tdarr reports a connected worker')
                        break
                    time.sleep(3)
                else:
                    raise TimeoutError('Tdarr worker did not register')


def manager_test(app, guest=False):
    """Exercise the real Docker management boundary, one completely new host per selection."""
    global PROJECT
    import secrets
    from web_guest import Manager, ROOT as management, wait_for
    apps = settings.catalog()
    assert app in settings.public(apps) and not running()
    if not guest:
        subprocess.run(['bash','install.sh'],check=True,stdout=subprocess.DEVNULL,timeout=420)
    api = Manager()
    wait_for(lambda: api.request('health')['ok'], 'HTTPS manager')
    api.request('pair',dict(code=(management/'web/pairing').read_text().strip(),
                            password=secrets.token_urlsafe(24)))
    state = api.state()
    assert all(not apps[a['id']].get('internal') for a in state['apps'])
    cfg = state['config']
    # Exercise the actual two-app personal cloud, including the shared folder.
    cfg['services'] = [app, 'filebrowser-quantum'] if app == 'syncthing' else [app]
    fields = {field for a in state['apps'] if a['id'] in cfg['services'] for field in a['requires']}
    if app in ('delugevpn','qbittorrentvpn'):
        assert {'PIAUNAME','PIAPASS','MB_REGION'}<=set(fields)
        error = api.request('plan',dict(config=cfg),expected=(400,))['error']
        assert 'PIA' in error, error
        assert not api.state()['installed']
        from vpn_smoke import vpn
        return vpn(app,apps,ROOT,docker,running)
    PROJECT = state['project']
    assert PROJECT and not running()
    credentials = {k:secrets.token_hex(18) for k in fields}
    plan = api.request('plan',dict(config=cfg,secrets=credentials))
    selected = settings.resolve(cfg['services'], apps)
    private = {name for name in selected if apps[name].get('internal')}
    assert plan['services']==selected and not api.state()['installed']
    assert set(plan['companions']) == private
    print('Reviewed plan for',app)
    api.job('apply',dict(id=plan['id']))
    data = management/'appdata'
    env = settings.read_env(data/'.env')
    assert env['MEDIABOX_SERVICES'].split()==selected
    assert env['BACKUP_KEEP']=='3'
    generated = [env[key] for key in settings.GENERATED if key in env]
    assert len(generated) == len(set(generated))
    assert all(len(secret) >= 32 for secret in generated)
    # The test process starts in the source checkout. Its independent Compose
    # render must use the manager's appdata directory, including folder checks.
    context = settings.PROJECT.set(data)
    try:
        model = engine.Stack(env,apps,data/'.images.json').model()
    finally:
        settings.PROJECT.reset(context)
    ready(app,model)
    if app == 'plex':
        account = api.request('plex?stack=my-stack')
        assert set(account)=={'version','claimed','revision'} and not account['claimed']
        assert account['version'] and len(account['revision'])==64
        rejected = api.job('action',dict(action='plex-claim',claimCode='invalid',revision=account['revision']),failure=True)
        assert 'fresh claim code' in rejected
        assert api.request('plex?stack=my-stack')==account
        for channel in ('beta','public'):
            change = api.request('plan',dict(config=dict(api.state()['config'],channel=channel)))
            assert change['plexChannel']==channel and 'plex' in change['change']
        print('Plex identity, invalid claim and changing channels verified without provider credentials')
    assert not any(model[name].get('ports') for name in private)
    if app == 'paperless-office':
        # Validate real extraction and PDF conversion from the private network.
        docker('exec', running()['paperless'], 'sh', '-ec', r"""
            work=$(mktemp -d)
            trap 'rm -rf "$work"' EXIT
            printf '%s' '{\rtf1\ansi MediaboxTestDocument\par}' >"$work/test.rtf"
            curl -fsS --max-time 15 -T "$work/test.rtf" -H 'Content-Type: application/rtf' \
                -H 'Accept: text/plain' "$PAPERLESS_TIKA_ENDPOINT/tika" | grep -q MediaboxTestDocument
            curl -fsS --max-time 25 -F "files=@$work/test.rtf" -o "$work/test.pdf" \
                "$PAPERLESS_TIKA_GOTENBERG_ENDPOINT/forms/libreoffice/convert"
            test "$(head -c 5 "$work/test.pdf")" = '%PDF-'
        """)
        print('Verified text extraction and PDF conversion for an Office document')
    if app == 'scrutiny':
        collector = model['scrutiny-collector']
        assert not collector.get('devices') and not collector.get('cap_add')
        assert not collector.get('privileged') and not collector.get('volumes')
    state = api.state()
    assert not state['issues'] and next(a['tip'] for a in state['apps'] if a['id']==app)
    assert set(state['config']['services']) == set(selected) - private
    public = json.dumps([state, plan])
    assert not any(v in public for v in [*credentials.values(), *generated])
    if private:
        update = api.request('plan',dict(config=state['config'],update=[app]))
        owned = {app, *settings.children(app, apps)}
        assert set(update['change']) == owned and update['updates']==[app]
        assert not api.request('plan',dict(config=state['config']))['id']
        api.job('action',dict(action='stop',app=app))
        for name, cid in running().items():
            active = docker('inspect','--format','{{.State.Running}}',cid)=='true'
            assert active == (name not in owned), name
        api.job('action',dict(action='start',app=app))
        ready(app,model)
    db = 'paperless' if app=='paperless-office' else app
    if db in POSTGRES:
        postgres(db, "CREATE TABLE mb_restore_test (val text); INSERT INTO mb_restore_test VALUES ('before')")
    elif app in MARKER_APPS:
        folder = data / app
        if app == 'syncthing':
            from xml.etree import ElementTree
            gui = ElementTree.parse(folder/'config/config.xml').find('gui')
            assert gui.findtext('user') == 'admin'
            assert gui.findtext('password') and gui.findtext('password') != credentials['SYNCTHING_PASS']
            folder /= 'Shared'
        marker = folder / '.mb-restore-test'
        marker.write_text('before')
        if app == 'syncthing':
            assert docker('exec', running()['filebrowser-quantum'], 'cat', '/srv/Shared/.mb-restore-test') == 'before'
    for op in ('doctor','benchmark','restart','backup'):
        print('Checking',op)
        api.job('action',dict(action=op))
        if op in ('backup','restart'):
            ready(app,model)
    report = data/'.benchmark.json'
    assert report.stat().st_mode & 0o777 == 0o600
    assert set(json.loads(report.read_text())['apps']) == set(model)
    snapshot, = api.state()['backups']
    if app=='minio':
        for _ in range(2):
            api.job('action',dict(action='backup'))
            ready(app,model)
        assert len(api.state()['backups'])==3
        print('Verified three consecutive backup and resume cycles')
    if db in POSTGRES:
        postgres(db, "UPDATE mb_restore_test SET val='after'")
        assert postgres(db, 'SELECT val FROM mb_restore_test') == 'after'
    elif app in MARKER_APPS:
        marker.write_text('after')
    api.job('action',dict(action='restore',snapshot=snapshot['id']))
    assert settings.read_env(data/'.env')==env and not api.state()['issues']
    ready(app,model)
    if db in POSTGRES:
        assert postgres(db, 'SELECT val FROM mb_restore_test') == 'before'
    elif app in MARKER_APPS:
        assert marker.read_text() == 'before'
        if app == 'syncthing':
            assert docker('exec', running()['filebrowser-quantum'], 'cat', '/srv/Shared/.mb-restore-test') == 'before'
    if app == 'paperless-office':
        cfg = api.state()['config']
        cfg['services'] = ['paperless']
        plan = api.request('plan',dict(config=cfg))
        assert set(plan['remove']) == {'paperless-office', 'gotenberg'}
        assert 'paperless' in plan['change']
        api.job('apply',dict(id=plan['id']))
        assert set(running()) == {'paperless','paperless-cache','paperless-db'}
        assert 'PAPERLESS_TIKA_ENABLED=' not in docker('inspect','--format','{{json .Config.Env}}',running()['paperless'])
        assert postgres(db, 'SELECT val FROM mb_restore_test') == 'before'
    print('PASS',app,'HTTPS install, readiness, diagnostics, restart, backup and restore')


if __name__ == '__main__':
    app = sys.argv[1]
    guest = sys.argv[2:] == ['--guest']
    if guest:
        if (app not in settings.public(settings.catalog()) or os.getenv('MB_FRESH_GUEST') != '1' or os.getuid() == 0
                or Path('/var/lib/cloud/data/instance-id').read_text().strip() != 'mediabox-web-test'):
            raise SystemExit('Disposable Ubuntu test VM required.')
        DOCKER = ['sudo', '-n', 'docker']
    elif os.getenv('GITHUB_ACTIONS') != 'true' or os.getenv('RUNNER_ENVIRONMENT') != 'github-hosted':
        raise SystemExit('Disposable hosted runner required.')
    if os.getenv('DOCKER_HOST') or docker('context','show') != 'default':
        raise SystemExit('Disposable hosted runner with local Docker required.')
    os.umask(0o077)
    if app in ('gluetun', 'tailscale'):
        subprocess.run([sys.executable, '-u', str(ROOT/'tests/network_smoke.py'), app], check=True)
    else:
        manager_test(app, guest)
