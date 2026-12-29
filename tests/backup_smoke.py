"""Disposable Ubuntu CI. Encrypted Duplicati round trip and a new catalog by digest."""
import http.client
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'lib'))
import backup_tools
import engine
import project
import recovery
import settings
import stacks


def wait_ready(ip):
    for _ in range(60):
        conn = http.client.HTTPConnection(ip, 4533, timeout=3)
        try:
            conn.request('GET', '/ping')
            if conn.getresponse().status == 200:
                return
        except (OSError, http.client.HTTPException):
            pass
        finally:
            conn.close()
        time.sleep(1)
    raise TimeoutError('Navidrome did not respond after startup.')


def roundtrip(base, source, image):
    dest, output = base / 'encrypted', base / 'restored'
    dest.mkdir()
    output.mkdir()
    key = secrets.token_hex(32)

    def run(command, mount, *args):
        # Each invocation has a new local database and no network. Only the encrypted
        # destination and the throwaway key are shared between backup and recovery.
        subprocess.run(['docker', 'run', '--rm', '--network', 'none',
                        '--user', f'{os.getuid()}:{os.getgid()}',
                        # Running the CLI skips LinuxServer's init script, which normally
                        # creates its private temporary directory and fixes config ownership.
                        '--tmpfs', '/run/duplicati-temp:rw,mode=1777',
                        '--tmpfs', '/config:rw,mode=1777',
                        '-e', 'HOME=/tmp', '-e', 'XDG_CONFIG_HOME=/tmp', '-e', 'MB_TEST_KEY',
                        '-v', f'{dest}:/vault', '-v', mount, '--entrypoint', '/bin/sh', image,
                        '-ec', 'exec /app/duplicati/duplicati-cli "$@" --passphrase="$MB_TEST_KEY"',
                        'duplicati-cli', command, 'file:///vault', *args, '--dbpath=/tmp/job.sqlite'],
                       check=True, timeout=360, env=dict(os.environ, MB_TEST_KEY=key))

    run('backup', f'{source}:/mediabox:ro', '/mediabox/latest/', '--encryption-module=aes')
    files = [p for p in dest.iterdir() if p.is_file()]
    assert files and all(p.name.endswith('.aes') for p in files)
    run('restore', f'{output}:/restored', '*', '--restore-path=/restored', '--restore-permissions=true',
        '--no-local-db=true')
    manifests = list(output.rglob('manifest.json'))
    assert len(manifests) == 1
    return manifests[0].parent


def verify(base):
    name = 'restore-' + secrets.token_hex(4)
    origin, replacement = base / 'old' / name, base / 'new' / name
    origin.mkdir(parents=True)
    replacement.mkdir(parents=True)
    settings.PROJECT.set(origin)
    apps = settings.catalog()
    old = settings.defaults(origin, '127.0.0.1', '127.0.0.0/8')
    old.update(COMPOSE_PROJECT_NAME=stacks.selected(), MEDIABOX_SERVICES='navidrome', MB_STORAGE='{}')
    exporter = dict(old, MEDIABOX_SERVICES='duplicati', DUPLICATI_KEY=secrets.token_hex(32),
                    DUPLICATI_PASS=secrets.token_hex(16))
    model = engine.Stack(exporter, apps).model()['duplicati']
    share = origin / backup_tools.SHARE
    assert any(v['source'] == str(share) and v['target'] == '/mediabox' and v['read_only']
               for v in model['volumes'])
    engine.deploy(old, apps)
    original = project.current(apps)
    try:
        wait_ready(old['IP_ADDRESS'])
        (origin / 'navidrome/fixture').write_bytes(b'restore drill')
        snapshot = engine.snapshot(original, restart=False)
        backup_tools._publish(origin, backup_tools.DEFAULT.copy(), snapshot)
    finally:
        original.call('down')

    restored = roundtrip(base, share, model['image'])
    assert recovery.snapshot_meta(restored) == recovery.snapshot_meta(snapshot)
    assert recovery._hash(restored / 'manifest.json') == recovery._hash(snapshot / 'manifest.json')
    print('Verified Duplicati AES restore without the source or local database.')

    settings.PROJECT.set(replacement)
    local = settings.defaults(replacement, '127.0.0.2', '127.0.0.0/8')
    local.update(COMPOSE_PROJECT_NAME=stacks.selected())
    new_folder = replacement / 'content/collection'
    new_folder.mkdir(parents=True)
    (replacement / 'backups').mkdir()
    restored.rename(replacement / 'backups' / snapshot.name)
    plan = backup_tools.inspect(replacement, snapshot.name)
    backup_tools.recover(dict(confirmed=True, snapshot=snapshot.name, digest=plan['digest'],
                              folders={old['MUSICDIR']: str(new_folder)}), apps, local)
    recovered = project.current(apps)
    try:
        wait_ready(local['IP_ADDRESS'])
        assert recovered.env['MUSICDIR'] == str(new_folder)
        assert recovered.lock.read_bytes() == original.lock.read_bytes()
        assert (replacement / 'navidrome/fixture').read_bytes() == b'restore drill'
        print('Recovered Navidrome at a new IP and music folder with its original image digest.')
    finally:
        recovered.call('down')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as work:
        verify(Path(work).resolve())
