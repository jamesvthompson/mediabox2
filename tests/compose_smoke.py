"""Native Compose validation plus live HTTPS checks on a disposable Ubuntu runner."""
import http.client
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE / "lib"))
import settings
import hardware
import integrations
from web_guest import Manager, ROOT


def render(root, selected, gpu="none", preset=False, channel='latest'):
    env = settings.defaults(root, "127.0.0.1", "127.0.0.0/8")
    env.update({k: "ci-dummy-value-2026" for k in settings.KEYS - env.keys()})
    env.update(PMSTAG=channel, MB_STORAGE='{}', MEDIABOX_SERVICES=" ".join(selected), PLEX_GPU=gpu, JELLYFIN_GPU=gpu)
    args = ["docker", "compose", "-p", "mediabox", "-f", "compose.base.yml"]
    for name in selected:
        for file in hardware.fragments(env, name):
            args.extend(["-f", f"modules/{file}.yml"])
        if gpu in ('intel','amd') and name in hardware.PLAYERS:
            env[name.upper()+'_RENDER_DEVICE'] = '/dev/dri/renderD129'
            env[name.upper()+'_RENDER_GID'] = '122'
    result = subprocess.check_output(args + ["config", "--format", "json"],
                                     env={**os.environ, **env}, cwd=root, timeout=30)
    services = json.loads(result)["services"]
    assert sorted(services) == sorted(selected), (selected, list(services))
    bindings = set()
    for name, spec in services.items():
        if name in hardware.PLAYERS and gpu in ('intel', 'amd'):
            assert 'renderD129' in str(spec['devices']) and '122' in spec['group_add']
        elif name in hardware.PLAYERS and gpu=='nvidia':
            assert spec['deploy']['resources']['reservations']['devices'][0]['driver']=='nvidia'
        else:
            assert not spec.get('devices') or name in ('delugevpn','qbittorrentvpn','gluetun')
        for p in spec.get("ports", []):
            binding = (p["host_ip"], p["published"], p["protocol"])
            assert binding not in bindings, (selected, binding)
            bindings.add(binding)
        for mount in spec.get("volumes", []):
            if preset:
                assert "docker.sock" not in mount.get("source", ""), name
            if mount["target"] == "/config" and name in {"sonarr", "radarr", "plex", "jellyfin"}:
                assert mount["source"] == str(root / name), (name, mount)
    if 'paperless' in services:
        web = services['paperless']
        enabled = 'paperless-office' in services
        assert ('PAPERLESS_TIKA_ENABLED' in web['environment']) == enabled
        assert web['environment']['PAPERLESS_DBHOST'] == 'paperless-db'
        assert {'default','paperless-private'} <= set(web['networks'])
        assert {'paperless-db','paperless-cache'} <= set(web['depends_on'])
        if enabled:
            assert web['environment']['PAPERLESS_TIKA_ENABLED']=='1'
            assert web['environment']['PAPERLESS_TIKA_ENDPOINT']=='http://paperless-office:9998'
            assert web['environment']['PAPERLESS_TIKA_GOTENBERG_ENDPOINT']=='http://gotenberg:3000'
            assert 'document-processing' in web['networks']
            assert {'gotenberg','paperless-office'} <= set(web['depends_on'])
            for name in ('gotenberg','paperless-office'):
                assert not services[name].get('ports')
                assert set(services[name]['networks']) == {'document-processing'}
            assert json.loads(result)['networks']['document-processing']['internal']
    if "plex" in services:
        assert services['plex']['image']=='plexinc/pms-docker:'+channel
        assert 'PLEX_CLAIM' not in services['plex'].get('environment',{})
        assert "ALLOWED_NETWORKS" not in services["plex"].get("environment", {})


def media_selection(tier, server, client):
    if tier == 'essential':
        return [server]
    return [server, 'sonarr', 'radarr', 'prowlarr', client] + (['seerr'] if tier == 'family' else [])


def matrix(root):
    apps = settings.catalog(root)
    count = 0
    for name, meta in settings.public(apps).items():
        if meta.get("risk") == "blocked":
            render(root, [name])
        else:
            render(root, settings.resolve([name, name], apps))
        count += 1
    for channel in ('public','beta'):
        render(root, ['plex'], channel=channel)
        count += 1
    # Either the feature or its parent may be selected first.
    render(root, settings.resolve(['paperless', 'paperless-office'], apps))
    count += 1
    for server in ("plex", "jellyfin", "emby"):
        for gpu in (hardware.MODES if server in hardware.PLAYERS else ("none",)):
            for tier in ("essential", "standard", "family"):
                for client in (settings.CLIENTS[:1] if tier == "essential" else settings.CLIENTS):
                    if apps[client].get('internal'):
                        continue
                    items = media_selection(tier, server, client)
                    assert settings.resolve(items, apps) == items
                    assert all(not apps[name].get('risk') for name in items)
                    render(root, items, gpu, True)
                    count += 1
    for server in ("plex","jellyfin","emby"):
        items = settings.resolve(media_selection('family',server,'gluetun'),apps)
        assert 'gluetun-qbit' in items
        render(root,items,preset=True)
        count += 1
    print(f"{count} native Compose configurations passed", flush=True)


def wait_for(ip, port, path, marker, timeout=100):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        conn = http.client.HTTPConnection(ip, port, timeout=4)
        try:
            conn.request("GET", path)
            response = conn.getresponse()
            if response.status == 200 and marker in response.read(65536):
                print(f"Ready on {port}{path}", flush=True)
                return
        except (http.client.HTTPException, OSError):
            pass
        finally:
            conn.close()
        time.sleep(2)
    raise TimeoutError(f"No expected HTTP response on {port}{path}")


def stats(containers):
    subprocess.run(["docker","stats","--no-stream","--format","{{.Name}} {{.CPUPerc}} {{.MemUsage}}",
                    *containers.values()],check=True,timeout=30)


def lifecycle(tier):
    """Install the real manager and exercise independent and coupled catalog changes."""
    assert tier in ('essential', 'standard', 'family')
    subprocess.run(['bash', 'install.sh'], cwd=SOURCE, check=True, stdout=subprocess.DEVNULL, timeout=420)
    api = Manager()
    password = secrets.token_urlsafe(24)
    api.request('pair', dict(code=(ROOT/'web/pairing').read_text().strip(), password=password))
    state = api.state()
    data = ROOT/'appdata'
    project = state['project']
    assert not state['installed']

    def containers():
        out = subprocess.check_output([
            'docker', 'ps', '-a', '--filter', 'label=com.docker.compose.project='+project,
            '--format', '{{.Label "com.docker.compose.service"}} {{.ID}}'
        ], text=True)
        return dict(line.split() for line in out.splitlines())

    def install(ids):
        cfg = api.state()['config']
        cfg.update(services=ids, keep=1, enabledPaths=['TVDIR','MOVIEDIR'])
        if tier=='family':
            cfg['channel']='beta'
        auto = tier=='standard'
        plan = api.request('plan', dict(config=cfg,autoConnect=auto))
        assert plan['services'] == ids and plan['autoConnect']==auto
        api.job('apply', dict(id=plan['id'],autoConnect=auto))
        assert set(containers()) == set(ids)

    def run(action, **args):
        return api.job('action', dict(action=action, **args))

    server = 'plex' if tier == 'family' else 'jellyfin'
    selected = media_selection(tier, server, 'sabnzbd')
    assert not containers() and not (data/'.env').exists()
    install(selected)
    env = settings.read_env(data/'.env')
    assert env['COMPOSE_PROJECT_NAME'] == project
    host = api.host
    if server == 'plex':
        # A real unclaimed Beta container downloads a public build on startup.
        # Check service identity and restart without linking a personal account.
        assert env['PMSTAG']=='beta'
        wait_for(host, 32400, '/identity', b'MediaContainer', timeout=180)
        # Exercise only the private test's local HTTPS preflight using the disposable manager.
        import plex_private
        local = plex_private.Manager(ROOT)
        assert local.request('session')['paired']
        local.request('login', dict(role='admin',password=password))
        try:
            plex_private.check_stack(local,project)
            before = plex_private.identity(local,project)
        finally:
            local.request('logout',{})
        print('PASS private VM helper verified manager TLS, login, stack and unclaimed identity')
        assert before['version'] and not before['claimed']
        run('restart',app='plex')
        wait_for(host, 32400, '/identity', b'MediaContainer', timeout=180)
        after = api.request('plex?stack='+project)
        assert after['version'] and not after['claimed'] and before['revision']==after['revision']
        print('PASS real Plex Beta image, unclaimed startup and restart with same identity')
        tool = ['docker','exec','--user','plex',containers()['plex'],
                '/usr/lib/plexmediaserver/Plex Transcoder','-hide_banner','-encoders']
        codecs = subprocess.check_output(tool,text=True)
        assert all(codec in codecs for codec in ('mjpeg','h264_vaapi','h264_nvenc'))
        wait_for(host, 5055, '/api/v1/settings/public', b'{')
    else:
        wait_for(host, 8096, '/System/Info/Public', b'Version')
    if tier in ('family','standard'):
        for port in (8989,7878,9696):
            wait_for(host,port,'/ping', b'OK')
    stats(containers())
    if tier=='standard':
        subprocess.run([sys.executable, 'tests/soak.py', project,'--seconds','3','--interval','1'],check=True)
        assert api.state()['setup']['connections'], 'First-run connections incomplete'
    run('doctor')
    run('gpu-test')
    if tier == 'standard':
        shared = Path(env['DLDIR'])/'completed'/'sample.txt'
        shared.write_text('import fixture')
        for name in ['sabnzbd','sonarr','radarr']:
            cid = containers()[name]
            assert subprocess.check_output(['docker','exec',cid,'cat','/data/completed/sample.txt']) == shared.read_bytes()
        run('connect')
        run('connect')
        # Read the live records directly. The worker redacts credential-related diagnostics.
        check = '\n'.join(integrations.connect(data, selected, env))
        assert check.count('matching entry already present') == 4, check
        assert check.count('root folder present') == 2, check
    run('backup')
    if tier=='family':
        subprocess.run([sys.executable,'-u','tests/plex_timing.py'],check=True,timeout=170)
    if tier != 'essential':
        print(f'PASS {len(selected)}-service {tier} stack with verified backup')
        return

    checkpoint, = api.state()['backups']
    assert not checkpoint['automatic']
    fixture = Path(env['MOVIEDIR'])/'fixture.srt'
    fixture.write_text('1\n00:00:00,000 --> 00:00:01,000\nMediabox sample\n')
    assert subprocess.check_output(['docker','exec',containers()['jellyfin'],'cat',
                                    '/media/movies/fixture.srt']) == fixture.read_bytes()
    install(['jellyfin','plex','emby'])
    wait_for(host,8096,'/System/Info/Public',b'Version')
    wait_for(host,32400,'/identity',b'MediaContainer')
    wait_for(host,8696,'/System/Info/Public',b'Version')
    active = {a['id']:a for a in api.state()['apps'] if a['selected']}
    assert set(active)=={'jellyfin','plex','emby'} and len({a['url'] for a in active.values()})==3
    print('PASS three media servers with separate launch links on the same library')
    install(['jellyfin'])
    backups = api.state()['backups']
    assert checkpoint in backups and sum(b['automatic'] for b in backups) == 1
    run('stop')
    run('start')
    run('restore', snapshot=checkpoint['id'])
    wait_for(host,8096,'/System/Info/Public',b'Version')
    assert fixture.read_text().endswith('Mediabox sample\n')
    print('PASS app add/remove, backup rotation, service controls and media preservation')


if __name__ == '__main__':
    if os.getenv('GITHUB_ACTIONS') != 'true' or os.getenv('RUNNER_ENVIRONMENT') != 'github-hosted':
        raise SystemExit('Run only on a disposable GitHub-hosted runner.')
    if os.getenv('DOCKER_HOST') or subprocess.check_output(
            ['docker', 'context', 'show'], text=True).strip() != 'default':
        raise SystemExit('Expected the local Docker daemon on a fresh runner.')
    tier = os.getenv('MEDIA_TIER', 'essential')
    if tier == 'essential':
        matrix(SOURCE)
    lifecycle(tier)
