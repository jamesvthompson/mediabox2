"""Credential-free container checks on a disposable Linux Docker host.

Pull the declared images, then isolate the applications from all external
networks. A successful authentication would be a failure in this fixture.
"""
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'lib'))
import engine
import network_tools
import settings


def docker(*args):
    return subprocess.check_output(['docker', *args], text=True, timeout=60).strip()


def inspect(cid):
    return json.loads(docker('inspect', cid))[0]


def wait_for(cid, *args):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        result = subprocess.run(['docker', 'exec', cid, *args], text=True,
                                capture_output=True, timeout=12)
        if result.returncode == 0:
            return result.stdout
        if not inspect(cid)['State']['Running']:
            break
        time.sleep(2)
    raise RuntimeError('Container did not pass its isolated startup check.')


def isolated_client(image, env, root):
    # Exercise the actual qBittorrent image on loopback after testing the VPN
    # startup gate. Don't publish ports or attach any network interface.
    cid = docker('run', '-d', '--network', 'none', '-e', 'WEBUI_PORT=8090',
                 '-e', 'PUID='+env['PUID'], '-e', 'PGID='+env['PGID'],
                 '-v', str(root/'gluetun-qbit')+':/config', image)
    try:
        config = inspect(cid)['HostConfig']
        assert config['NetworkMode'] == 'none' and not config['PortBindings']
        for attempt in range(2):
            if attempt:
                docker('restart', cid)
            status = wait_for(cid, 'curl', '--max-time', '5', '-s', '-o', '/dev/null',
                              '-w', '%{http_code}', 'http://127.0.0.1:8090/')
            assert status in ('200','301','302','303','307','401'), status
        print('PASS qBittorrent web interface on isolated loopback after startup and restart.')
    finally:
        docker('rm', '-f', '-v', cid)


def gluetun(stack, model, root):
    client = model['gluetun-qbit']
    assert client['network_mode'] == 'service:gluetun' and not client.get('ports')
    assert client['depends_on']['gluetun']['condition'] == 'service_healthy'
    assert [p['target'] for p in model['gluetun']['ports']] == [8090]
    assert Path('/dev/net/tun').exists(), 'Enable tun for this test guest.'
    try:
        with network_tools.enrollment(stack.env, root):
            stack.call('up', '-d', '--wait', '--wait-timeout', '45')
    except RuntimeError:
        data = inspect(stack.call('ps', '-a', '-q', 'gluetun', capture=True).strip())
        assert data['State']['StartedAt'].startswith('20')
        assert data['State'].get('Health', {}).get('Status') != 'healthy'
        assert data['HostConfig']['NetworkMode'] == 'none'
        client_id = stack.call('ps', '-a', '-q', 'gluetun-qbit', capture=True).strip()
        if client_id:
            client_state = inspect(client_id)['State']
            assert client_state['Status'] == 'created' and not client_state['Running']
        assert not (root/'gluetun/openvpn_password').exists()
        print('PASS unavailable VPN blocked client startup and rolled back credentials.')
    else:
        raise AssertionError('qBittorrent must stay down when the VPN cannot connect.')
    isolated_client(client['image'], stack.env, root)


def tailscale(stack, model, root):
    service = model['tailscale']
    assert not service.get('ports') and not service.get('devices') and not service.get('cap_add')
    assert [v['target'] for v in service['volumes']] == ['/var/lib/tailscale']
    expected = network_tools.serve_config(['jellyfin'])
    # Compose config may escape dollars so its output can be parsed again.
    # The actual bytes passed to containerboot must still match exactly below.
    rendered = service['environment']['MB_SERVE_JSON']
    assert rendered.replace('$$','$') == expected, repr(rendered)
    with network_tools.enrollment(stack.env, root):
        stack.call('up', '-d', '--no-deps', 'tailscale')
        cid = stack.call('ps', '-a', '-q', 'tailscale', capture=True).strip()
        data = inspect(cid)
        assert data['HostConfig']['NetworkMode'] == 'none'
        assert data['Config']['User'] == f"{os.getuid()}:{os.getgid()}"
        assert 'tskey-auth-' not in json.dumps(data)
        try:
            wait_for(cid, 'test', '-S', '/tmp/tailscaled.sock')
        except RuntimeError:
            messages = subprocess.run(['docker','logs','--tail','30',cid],text=True,capture_output=True)
            for line in (messages.stdout+messages.stderr).splitlines():
                if any(k in line.lower() for k in ('denied','failed','fatal','not found','read-only','error')):
                    if not any(k in line.lower() for k in ('auth','key','token','secret','password')):
                        print(line[:240])
            raise
        assert docker('exec', cid, 'cat', '/tmp/serve.json') == expected
        assert not (root/'tailscale/tailscaled.state').is_symlink()
        wait_for(cid, 'test', '-s', '/var/lib/tailscale/tailscaled.state')
        assert (root/'tailscale/tailscaled.state').stat().st_uid == os.getuid()
        assert inspect(cid)['State']['Health']['Status'] != 'healthy'
    assert not (root/'tailscale/.mb-enroll').exists()
    print('PASS private Serve configuration, userspace daemon, unprivileged state and auth cleanup.')


def review(app, selected, ids, env):
    """Use the freshly installed HTTPS manager, without deploying a live VPN."""
    from web_guest import Manager, ROOT as management, wait_for

    manager = Manager()
    wait_for(lambda: manager.request('health')['ok'], 'HTTPS manager')
    manager.request('pair', dict(code=(management/'web/pairing').read_text().strip(),
                                 password=secrets.token_urlsafe(24)))
    state = manager.state()
    config = dict(state['config'], services=selected)
    fields = next(a['requires'] for a in state['apps'] if a['id'] == app)
    credentials = {k:env[k] for k in env.keys() & network_tools.INPUTS}
    assert set(fields) == set(credentials)
    assert not any(a['id'] == 'gluetun-qbit' for a in state['apps'])
    manager.request('plan', dict(config=config), expected=(400,))
    if app == 'tailscale':
        invalid = dict(credentials, TS_APPS='gluetun')
        manager.request('plan', dict(config=config, secrets=invalid), expected=(400,))
    plan = manager.request('plan', dict(config=config, secrets=credentials))
    assert plan['services'] == ids
    assert plan['companions'] == (['gluetun-qbit'] if app == 'gluetun' else [])
    fresh = manager.state()
    assert not fresh['installed'] and not (management/'appdata'/app).exists()
    response = json.dumps([plan, fresh])
    assert all(env[k] not in response for k in env.keys() & network_tools.SENSITIVE)
    print('PASS HTTPS installer reviewed dependencies and rejected invalid network settings.')


def run(app, root):
    settings.PROJECT.set(root)
    apps = settings.catalog()
    selected = [app] if app == 'gluetun' else ['tailscale', 'jellyfin']
    ids = settings.resolve(selected, apps)
    env = settings.defaults(root, '127.0.0.1', '127.0.0.0/8')
    env.update(MEDIABOX_SERVICES=' '.join(ids), MB_STORAGE='{}',
               COMPOSE_PROJECT_NAME='mb-offline-'+secrets.token_hex(6))
    try:
        network_tools.configure(env, ids, root)
    except ValueError:
        pass
    else:
        raise AssertionError('Missing credentials accepted.')
    if app == 'gluetun':
        env.update(GLUETUN_PROVIDER='protonvpn', GLUETUN_USER=secrets.token_hex(12),
                   GLUETUN_PASS=secrets.token_hex(24))
    else:
        env.update(TS_APPS='jellyfin', TS_AUTHKEY='tskey-auth-'+secrets.token_hex(24))
    network_tools.configure(env, ids, root)
    if os.getenv('MB_FRESH_GUEST') == '1':
        review(app, selected, ids, env)
    stack = engine.Stack(env, apps)
    model = stack.model()
    assert all(env[k] not in json.dumps(model) for k in ('GLUETUN_PASS','TS_AUTHKEY') if k in env)
    engine.prepare_paths(model, env)
    stack.call('pull', '--quiet', *([app, 'gluetun-qbit'] if app == 'gluetun' else [app]))
    override = root/'offline.yml'
    override.write_text(f"services:\n  {app}:\n    network_mode: none\n    restart: 'no'\n    ports: !reset []\n")
    stack.files.append(override)
    isolated = stack.model()[app]
    assert isolated['network_mode'] == 'none' and not isolated.get('ports')
    try:
        (gluetun if app == 'gluetun' else tailscale)(stack, model, root)
    finally:
        stack.call('down', '--volumes')
    print('LIMITED', app, 'offline checks only. No provider login or live tunnel.')


if __name__ == '__main__':
    if sys.argv[1:] not in (['gluetun'], ['tailscale']):
        raise SystemExit('Usage: python3 tests/network_smoke.py gluetun|tailscale')
    if not sys.platform.startswith('linux') or not os.getuid():
        raise SystemExit('Use a disposable Linux VM as a non-root Docker user.')
    if os.getenv('MB_FRESH_GUEST') == '1':
        if Path('/var/lib/cloud/data/instance-id').read_text().strip() != 'mediabox-web-test':
            raise SystemExit('Disposable Ubuntu test VM required.')
    elif os.getenv('GITHUB_ACTIONS') != 'true' or os.getenv('RUNNER_ENVIRONMENT') != 'github-hosted':
        raise SystemExit('Disposable hosted runner required.')
    if os.getenv('DOCKER_HOST') or docker('context', 'show') != 'default':
        raise SystemExit('Local Docker required.')
    with tempfile.TemporaryDirectory(prefix='mb-network-') as directory:
        run(sys.argv[1], Path(directory).resolve())
