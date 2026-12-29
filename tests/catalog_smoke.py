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
import volumes

PATHS = {
    'plex': '/identity', 'jellyfin': '/System/Info/Public', 'emby': '/System/Info/Public',
    'seerr': '/api/v1/settings/public', 'sonarr': '/ping', 'radarr': '/ping',
    'prowlarr': '/ping', 'lidarr': '/ping', 'filebrowser': '/filebrowser/',
    'homer': '/assets/config.yml', 'minio': '/minio/health/live',
    'portainer': '/api/status', 'tdarr-node': '/', 'byparr': '/docs',
}


def docker(*args):
    return subprocess.check_output(['docker', *args], text=True, timeout=45).strip()


def cli(*args):
    print("STEP", *args)
    # Real interactive secret entry is simulated locally, never passed in arguments.
    code = """import runpy, sys, getpass, secrets
sys.path.insert(0,"lib")
sys.stdin.isatty=lambda: True
getpass.getpass=lambda prompt: secrets.token_hex(18)
runpy.run_path('lib/mediabox.py',run_name='__main__')
"""
    cmd = ([sys.executable, '-c', code] if args[0] == 'install' and
           args[1] in ('minio','duplicati','sqlitebrowser','tdarr-node') else [str(ROOT/'mediabox.sh')])
    p = subprocess.run(cmd+list(args), stdin=subprocess.DEVNULL, timeout=420, cwd=ROOT,
                       text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if p.returncode:
        print(p.stdout[-2000:])
        raise RuntimeError(f'{args[0]} exited {p.returncode}')
    return p.stdout


PROJECT = 'mediabox'


def running():
    out = docker('ps','-a','--filter','label=com.docker.compose.project='+PROJECT,
                 '--format','{{.Label "com.docker.compose.service"}} {{.ID}}')
    return dict(row.split() for row in out.splitlines())


def ready(app, model):
    ids = running()
    assert set(ids) == set(model), ids
    # The node shares the server network. Test its process as well as the UI.
    ui = 'tdarr' if app == 'tdarr-node' else app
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
    for service, cid in ids.items():
        data = json.loads(docker('inspect', cid))[0]
        print("STATE",service,data['State']['Status'],'restarts',data['RestartCount'])
        assert data['State']['Running'] and not data['RestartCount']
        if service in ('watchtower','tdarr-node'):
            logs = subprocess.run(['docker','logs',cid],stdout=subprocess.PIPE,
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


def main(app):
    apps = settings.catalog()
    assert app in apps and not running() and not (ROOT/'.env').exists()
    cli('plan',app)
    if app in ('delugevpn','qbittorrentvpn'):
        from vpn_smoke import vpn
        return vpn(app,apps,ROOT,docker,running)
    assert not (ROOT/'.env').exists() and not running()
    cli('install',app,'--yes','--allow-risk')
    env = settings.read_env(ROOT/'.env')
    assert env['MEDIABOX_SERVICES'].split() == settings.resolve([app],apps)
    assert env['BACKUP_KEEP']=='3'
    model = engine.Stack(env,apps,ROOT/'.images.json').model()
    ready(app,model)
    from first_run import TIPS
    guidance=cli('setup','--yes')
    assert TIPS[app] in guidance
    report=ROOT/'.benchmark.json'
    assert report.stat().st_mode & 0o777 == 0o600
    baseline=json.loads(report.read_text())
    assert baseline['stage']=='startup' and set(baseline['apps'])==set(model)
    assert 'Backup preview only' in cli('backups')
    cli('status')
    cli('doctor')
    cli('restart')
    ready(app,model)
    cli('backup','--yes')
    for cid in running().values():
        state=json.loads(docker('inspect',cid))[0]['State']
        assert state['Running'] and state.get('Health',{}).get('Status','healthy')=='healthy'
    ready(app,model)
    checkpoint, = (ROOT/'backups').glob('*/manifest.json')
    cli('restore',str(checkpoint.parent),'--yes')
    assert settings.read_env(ROOT/'.env')==env
    ready(app,model)
    print('PASS',app,'install, guidance, benchmark, readiness, restart, backup and restore')


def manager_test(app):
    """Exercise the real Docker management boundary, one completely new host per selection."""
    global PROJECT
    import secrets
    from web_guest import Manager, ROOT as management
    apps = settings.catalog()
    assert app in apps and not running()
    subprocess.run(['bash','install.sh'],check=True,stdout=subprocess.DEVNULL,timeout=420)
    api = Manager()
    api.request('pair',dict(code=(management/'web/pairing').read_text().strip(),
                            password=secrets.token_urlsafe(24)))
    state = api.state()
    cfg = state['config']
    cfg['services'] = [app]
    fields = next(a['requires'] for a in state['apps'] if a['id']==app)
    if app in ('delugevpn','qbittorrentvpn'):
        assert {'PIAUNAME','PIAPASS','MB_REGION'}<=set(fields)
        api.request('plan',dict(config=cfg),expected=(400,))
        assert not api.state()['installed']
        from vpn_smoke import vpn
        return vpn(app,apps,ROOT,docker,running)
    PROJECT = state['project']
    assert PROJECT=='mediabox-media' and not running()
    credentials = {k:secrets.token_hex(18) for k in fields}
    plan = api.request('plan',dict(config=cfg,secrets=credentials))
    assert plan['services']==settings.resolve([app],apps) and not api.state()['installed']
    print('Reviewed plan for',app)
    api.job('apply',dict(id=plan['id']))
    data = management/'appdata'
    env = settings.read_env(data/'.env')
    assert env['MEDIABOX_SERVICES'].split()==settings.resolve([app],apps)
    assert env['BACKUP_KEEP']=='3'
    # The test process starts in the source checkout. Its independent Compose
    # render must use the manager's appdata directory, including folder checks.
    engine.ROOT = settings.ROOT = volumes.ROOT = data
    model = engine.Stack(env,apps,data/'.images.json').model()
    ready(app,model)
    state = api.state()
    assert not state['issues'] and next(a['tip'] for a in state['apps'] if a['id']==app)
    assert not any(v in json.dumps(state) for v in credentials.values())
    for op in ('doctor','benchmark','restart','backup'):
        print('Checking',op)
        api.job('action',dict(action=op))
        if op in ('backup','restart'):
            ready(app,model)
    snapshot, = api.state()['backups']
    if app=='minio':
        for _ in range(2):
            api.job('action',dict(action='backup'))
            ready(app,model)
        assert len(api.state()['backups'])==3
        print('Verified three consecutive backup and resume cycles')
    api.job('action',dict(action='restore',snapshot=snapshot['id']))
    assert settings.read_env(data/'.env')==env and not api.state()['issues']
    ready(app,model)
    print('PASS',app,'HTTPS install, readiness, diagnostics, restart, backup and restore')


if __name__ == '__main__':
    if (os.getenv('GITHUB_ACTIONS') != 'true' or os.getenv('RUNNER_ENVIRONMENT') != 'github-hosted'
            or os.getenv('DOCKER_HOST') or docker('context','show') != 'default'):
        raise SystemExit('Disposable hosted runner with local Docker required.')
    os.umask(0o077)
    try:
        if os.getenv('MB_WEB_CATALOG')=='1':
            manager_test(sys.argv[1])
        else:
            main(sys.argv[1])
    finally:
        for name, cid in running().items():
            state = json.loads(docker('inspect',cid))[0]
            if state['Config']['Labels'].get('com.docker.compose.project.working_dir') == str(ROOT):
                print('FINAL', name, state['State']['Status'], state['State']['ExitCode'])
                docker('rm','-f',cid)
