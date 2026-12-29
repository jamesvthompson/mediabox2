#!/usr/bin/env bash
# Only in the disposable Ubuntu guest created by tests/web_fresh.sh.
set -euo pipefail
umask 077
source /etc/os-release
[[ $ID:$VERSION_ID == ubuntu:24.04 && $USER == ubuntu && ! -e $HOME/mediabox-web ]]
[[ $(cloud-init query instance_id) == mediabox-web-test ]] || exit 2
[[ $GITHUB_SHA =~ ^[a-f0-9]{40}$ && $GITHUB_REPOSITORY =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]]
if command -v docker; then exit 2; fi
if [[ ${MB_GUEST_PRODUCTION:-0} == 1 ]]; then
    [[ $GITHUB_REPOSITORY == mediaboxstack/Mediabox ]]
    # This is the published release command with noninteractive host approval.
    curl -fsSL --retry 4 https://raw.githubusercontent.com/mediaboxstack/Mediabox/v1.0.0-beta.1/install.sh -o mediabox-install.sh
    cmp install.sh mediabox-install.sh
    bash mediabox-install.sh --accept-host-setup > "$HOME/receipt"
else
    # Before publication test this exact commit, including standalone source retrieval.
    curl -fsSL --retry 4 "https://raw.githubusercontent.com/$GITHUB_REPOSITORY/$GITHUB_SHA/install.sh" -o mediabox-install.sh
    cmp install.sh mediabox-install.sh
    MB_REPOSITORY=$GITHUB_REPOSITORY bash mediabox-install.sh --accept-host-setup --revision "$GITHUB_SHA" > "$HOME/receipt"
fi
if id -nG | grep -qw docker; then exit 1; fi
grep -q '^Open https://' "$HOME/receipt"
rm "$HOME/receipt"
PYTHONPATH=tests python3 -u - <<'PY'
from pathlib import Path
import secrets
import socket
import subprocess
from web_guest import Manager, ROOT, wait_for

def host(*args, fail=False):
    result = subprocess.run(['bash', 'install.sh', *args], stdout=subprocess.DEVNULL)
    assert (result.returncode != 0) == fail, (args, result.returncode)

def docker(*args):
    return subprocess.check_output(['sudo', '-n', 'docker', *args], text=True).strip()

def healthy():
    for service in ('web','worker'):
        name = 'mediabox-management-'+service+'-1'
        assert docker('inspect', '-f', '{{.State.Health.Status}}', name) == 'healthy'
        assert docker('inspect', '-f', '{{index .Config.Labels "com.docker.compose.project.working_dir"}}', name) == str(ROOT)
    assert not (ROOT/'.manager-recovery.json').exists()

def login():
    session = Manager()
    session.request('login', dict(role='admin', password=password))
    return session

def switch(api, action, **fields):
    original = docker('inspect', '-f', '{{.Id}}', 'mediabox-management-worker-1')
    api.request('action', dict(action=action, **fields))
    # Sessions live only in the web process. Wait for the detached helper to
    # finish and reauthenticate against the same certificate and account.
    def done():
        containers = docker('ps', '-a', '--filter', 'name=mediabox-management-updater', '--format', '{{.Names}}')
        return not containers and not (ROOT/'.manager-recovery.json').exists() and docker(
            'inspect', '-f', '{{.Id}}', 'mediabox-management-worker-1') != original
    wait_for(done, action, 360)
    healthy()
    return login()

healthy()
api = Manager()
password = secrets.token_urlsafe(24)
api.request('pair', dict(code=(ROOT/'web/pairing').read_text().strip(), password=password))
first = api.state()['manager']['current']
assert 'No saved build' in api.job('action', dict(action='manager-update'), failure=True)
assert not api.state()['manager']['previous']
cert = (ROOT/'web/cert.pem').read_bytes()
auth = (ROOT/'web/auth.json').read_bytes()
print('Standalone installation, service health and pairing verified')

# Build a distinguishable local revision in the disposable guest.
with Path('webserver/server.py').open('a') as f:
    f.write('\n# local release rehearsal\n')
host('--prepare-update')
state = api.state()['manager']
second = state['prepared']
assert second and second != first and state['current'] == first
api = switch(api, 'manager-update')
state = api.state()['manager']
assert state['current'] == second and not state['prepared'] and state['previous'] == first
api = switch(api, 'manager-rollback')
assert api.state()['manager']['current'] == first
host('--rollback')
healthy()
api = login()
assert api.state()['manager']['current'] == second
print('Staged activation, browser rollback and offline host rollback verified')

# Block only the proposed address. The original settings and credentials
# must come back even when this attempted repair generates a pairing code.
saved = (ROOT/'compose.yaml').read_bytes()
with socket.socket() as blocker:
    blocker.bind((api.host, 0))
    blocker.listen()
    host('--port', str(blocker.getsockname()[1]), '--repair-code', fail=True)
healthy()
assert (ROOT/'compose.yaml').read_bytes() == saved
assert (ROOT/'web/cert.pem').read_bytes() == cert
assert (ROOT/'web/auth.json').read_bytes() == auth and not (ROOT/'web/pairing').exists()
api = login()
assert 'restored' in api.state()['manager']['status']
print('Failed replacement restored settings, credentials, certificate and service health')

one, two = [Path.home()/p for p in ('storage-one', 'storage-two')]
for folder in (one, two):
    folder.mkdir()
    (folder/'keep').write_text('untouched')
host('--storage', str(one), '--storage', str(two))
api = login()
assert {r['path'] for r in api.state()['manager']['storage']} == {str(one), str(two)}
(one/'media').mkdir()
(two/'new-media').mkdir()
(one/'media/movie').write_bytes(b'verify my content')
host('--copy-storage', str(one/'media'), str(two/'new-media'))
assert (two/'new-media/movie').read_bytes() == (one/'media/movie').read_bytes() == b'verify my content'
host('--copy-storage', str(one/'media'), str(two/'new-media'), fail=True)
docker('create', '--name', 'mount-check', '--mount', f'type=bind,source={one},target=/data',
       'mediabox-worker:'+second[:16])
host('--remove-storage', str(one), fail=True)
assert 'still uses' in api.job('action', dict(action='retire-storage',path=str(one)), failure=True)
docker('rm', 'mount-check')
api = switch(api, 'retire-storage', path=str(one))
assert [r['path'] for r in api.state()['manager']['storage']] == [str(two)]
# A retired, disconnected disk may no longer exist on the host.
two.rename(two.with_name('disconnected'))
host('--remove-storage', str(two))
healthy()
assert not login().state()['manager']['storage']
assert (one/'keep').read_text() == (two.with_name('disconnected')/'keep').read_text() == 'untouched'
print('Stopped bind guard, browser retirement, missing disk removal and data retention verified')

# A staged image can start but fail the HTTPS health check.
Path('webserver/server.py').write_text('import time\ntime.sleep(300)\n')
host('--prepare-update')
api = switch(login(), 'manager-update')
state = api.state()['manager']
assert state['current'] == second and 'restored' in state['status']
assert (ROOT/'web/auth.json').read_bytes() == auth
print('Unhealthy staged build automatically recovered both previous manager containers')
PY
