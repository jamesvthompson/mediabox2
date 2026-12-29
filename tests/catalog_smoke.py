"""One fresh Ubuntu VM per service. Never use personal accounts or existing data."""
import http.client
import json
import os
from pathlib import Path
import secrets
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


def running():
    out = docker('ps','-a','--filter','label=com.docker.compose.project=mediabox',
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


def offline_client(app, image, port):
    """Exercise only the client UI on loopback, in a separate container without a NIC."""
    cid = docker('run','-d','--network','none','-e','VPN_ENABLED=no','-e','ENABLE_PRIVOXY=no',
                 '-e',f'PUID={os.getuid()}','-e',f'PGID={os.getgid()}',image)
    try:
        state = json.loads(docker('inspect',cid))[0]
        assert state['HostConfig']['NetworkMode']=='none' and not state['HostConfig']['PortBindings']
        for attempt in range(2):
            if attempt:
                docker('restart',cid)
            deadline=time.monotonic()+60
            while time.monotonic()<deadline:
                p=subprocess.run(['docker','exec',cid,'curl','-s','-o','/dev/null','-w','%{http_code}',
                                  '--max-time','3',f'http://127.0.0.1:{port}/'],
                                 text=True,capture_output=True,timeout=8)
                if p.returncode==0 and p.stdout in ('200','301','302','303','307','401'):
                    print("OFFLINE",app,"HTTP",p.stdout,"after",('restart' if attempt else 'startup'))
                    break
                time.sleep(2)
            else:
                raise TimeoutError(f'{app} did not answer on isolated loopback')
    finally:
        docker('rm','-f','-v',cid)


def vpn(app, apps):
    # No credentials, public VPN endpoint or real tunnel. Keep the client isolated.
    p = subprocess.run([str(ROOT/'mediabox.sh'),'install',app,'--yes'],stdin=subprocess.DEVNULL,
                       capture_output=True,text=True,timeout=60)
    assert p.returncode and 'PIA' in p.stderr and not running() and not (ROOT/'.env').exists()
    ip, network = next(iter(settings.addresses().items()))
    env = settings.defaults(ROOT, ip, network)
    env.update(MEDIABOX_SERVICES=app, PIAUNAME='fixture', PIAPASS=secrets.token_hex(18))
    stack = engine.Stack(env,apps)
    model = stack.model()
    assert model[app]['environment']['VPN_ENABLED'] == 'yes'
    stack.lock_images(model, ROOT/'.fixture.json')
    engine.prepare_paths(model,env)
    offline = ROOT/'.offline.json'
    offline.write_text(json.dumps({'networks':{'default':{'internal':True}}}))
    stack.files.append(offline)
    stack.call('up','-d')
    time.sleep(8)
    data = json.loads(docker('inspect',running()[app]))[0]
    assert data['State']['StartedAt'].startswith('20')
    assert data['RestartCount'] or not data['State']['Running'], 'Expected rejection without profile'
    print('VPN guard',app,'did not remain up without a provider profile',data['State']['Status'])
    stack.call('down')
    offline_client(app, data['Image'], apps[app]['port'])
    print('LIMITED',app,'credential refusal and client-only startup/restart. No live tunnel.')


def main(app):
    apps = settings.catalog()
    assert app in apps and not running() and not (ROOT/'.env').exists()
    cli('plan',app)
    if app in ('delugevpn','qbittorrentvpn'):
        return vpn(app,apps)
    assert not (ROOT/'.env').exists() and not running()
    cli('install',app,'--yes','--allow-risk')
    env = settings.read_env(ROOT/'.env')
    assert env['MEDIABOX_SERVICES'].split() == settings.resolve([app],apps)
    model = engine.Stack(env,apps,ROOT/'.images.json').model()
    ready(app,model)
    cli('status')
    cli('doctor')
    cli('restart')
    ready(app,model)
    cli('backup','--yes')
    ready(app,model)
    checkpoint, = (ROOT/'backups').glob('*/manifest.json')
    cli('restore',str(checkpoint.parent),'--yes')
    assert settings.read_env(ROOT/'.env')==env
    ready(app,model)
    print('PASS',app,'plan, install, readiness, status, doctor, restart, backup and restore')


if __name__ == '__main__':
    if (os.getenv('GITHUB_ACTIONS') != 'true' or os.getenv('RUNNER_ENVIRONMENT') != 'github-hosted'
            or os.getenv('DOCKER_HOST') or docker('context','show') != 'default'):
        raise SystemExit('Disposable hosted runner with local Docker required.')
    os.umask(0o077)
    try:
        main(sys.argv[1])
    finally:
        for name, cid in running().items():
            state = json.loads(docker('inspect',cid))[0]
            if state['Config']['Labels'].get('com.docker.compose.project.working_dir') == str(ROOT):
                print('FINAL', name, state['State']['Status'], state['State']['ExitCode'])
                docker('rm','-f',cid)
