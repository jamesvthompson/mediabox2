"""Shared project operations. No terminal input, HTTP or UI dependencies."""
import base64
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import secrets

import advanced
import network_tools
import engine
import legacy
import recovery
import volumes
from settings import PATHS, ROOT, mount_ids, project_root, read_env, require, validate


def _speedtest_key():
    return 'base64:' + base64.b64encode(secrets.token_bytes(32)).decode()


def legacy_env(info, env, apps, selected=None):
    ids = legacy.legacy_env(info, env, apps, selected)
    # Upstream used the old tracker directly in ./speedtest. Keep that data
    # intact and give the separate, new tracker its own key on first run.
    tracker = info['root'] / 'speedtest' / 'current'
    if 'speedtest' in ids and not tracker.exists() and not tracker.is_symlink():
        env.setdefault('SPEEDTEST_KEY', _speedtest_key())
    return ids


def finish_config(env, ids, apps, root, action):
    """Resolve generated keys and validate the reviewed catalog configuration."""
    recovery.keep_count(env)
    if action == 'import':
        used = volumes.used(env, ids) if 'MB_STORAGE' in env else PATHS
        for key in used:
            path = Path(env[key])
            # Older installations omitted some optional folders. The manager
            # can provision its own defaults but must never invent old paths.
            require(path.is_relative_to(root/'content') or path.is_dir(), f'Check legacy path {path}')
    keys = {key for name in ids for key in apps[name].get('config_requires', '').split(',') if key}
    if 'tdarr-node' in ids:
        if not env.get('TDARR_API_KEY'):
            env['TDARR_API_KEY'] = 'tapi_' + secrets.token_hex(24)
        require(env.get('TDARR_ADMIN_PASS'), 'Enter the first Tdarr administrator password.')
    else:
        env.pop('TDARR_API_KEY', None)
        env.pop('TDARR_ADMIN_PASS', None)
    if 'SPEEDTEST_KEY' in keys:
        if not env.get('SPEEDTEST_KEY'):
            data = root/'speedtest/current'
            require(action != 'import' and not (data.is_dir() and any(data.iterdir())),
                    'Retained Speedtest data. Restore a backup or supply the original Speedtest application key.')
            env['SPEEDTEST_KEY'] = _speedtest_key()
        key = env['SPEEDTEST_KEY']
        require(key.startswith('base64:') and len(base64.b64decode(key[7:], validate=True)) == 32,
                'Use the saved base64 Speedtest application key.')
    for k in ('PIAUNAME', 'PIAPASS', 'MINIO_PASS', 'DUPLICATI_PASS', 'SQLITE_PASS', 'DUPLICATI_KEY'):
        if k not in keys:
            if k != 'DUPLICATI_KEY':
                env.pop(k, None)
            continue
        if k == 'DUPLICATI_KEY' and not env.get(k):
            require(not (root/'duplicati').is_dir() and action != 'import',
                    'Enter the original Duplicati settings key.')
            env[k] = secrets.token_hex(32)
        require(env.get(k) and env[k].isprintable(), f'Enter the missing application credential ({k}).')
    if 'MINIO_PASS' in keys:
        require(len(env['MINIO_PASS']) >= 8, 'MinIO requires at least 8 characters.')
    advanced.configure(env,ids,apps,root)
    network_tools.configure(env,ids,root)
    validate(env, apps)


def current(apps):
    root = project_root(ROOT)
    config = root/'.env'
    if not config.exists():
        require(not config.is_symlink(), 'Do not link private settings.')
        require(not any((root/x).exists() for x in ['docker-compose.yml','.mediabox_state','.images.json','.mounts.json']),
                'Incomplete or legacy settings found. Restore a verified backup or import into a separate directory.')
        return None
    require(not config.is_symlink() and config.stat().st_mode & 0o077 == 0,
            'Private settings required. Import an original Mediabox server into a separate directory.')
    env = read_env(config)
    return engine.Stack(env,apps,root/'.images.json')


def restore(path,apps,old):
    root = project_root(ROOT)
    meta = recovery.snapshot_meta(path)
    data = path/'data'
    env = read_env(data/'.env')
    target = engine.Stack(env,apps,data/'.images.json')
    require(target.ids == meta['services'] and (not old or old.env['COMPOSE_PROJECT_NAME']==meta['project']),
            'Snapshot does not match the project.')
    mounts = json.loads((data/'.mounts.json').read_text())
    require(mount_ids(env,mounts)==mounts,'Backup disks have changed.')
    engine.check_project(env)
    target.model()
    engine.check_hardware(env,target.ids,profile_root=data.absolute())
    if old:
        recovery.check_space(root,old.ids)
        engine.snapshot(old,restart=False)
        old.call('down')
    recovery.restore(root,path)
    restored = current(apps)
    if 'MB_STORAGE' in restored.env:
        engine.verify_mounts(restored)
    restored.up()
    print('Restore verified. Check your applications and databases.')


@contextmanager
def locked():
    root = project_root(ROOT)
    fd=os.open(root/'.mediabox.lock',os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'r+'):
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('Another Mediabox operation is running.') from None
        yield
