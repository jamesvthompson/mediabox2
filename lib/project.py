"""Shared project operations. No terminal input, HTTP or UI dependencies."""
import base64
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import secrets

import engine
import integrations
import recovery
from settings import ROOT, PATHS, mount_ids, read_env, require, validate

CONFIG = ROOT/'.env'


def finish_config(env,ids,apps,root,action,*,ask_secret=None,edit_secrets=False):
    """Resolve generated keys, preserve existing credentials and validate once."""
    def prompt(label, message):
        require(ask_secret is not None, message)
        return ask_secret(label)

    recovery.keep_count(env)
    keys = {key for name in ids for key in apps[name].get('config_requires','').split(',') if key}
    if 'tdarr-node' in ids:
        if not env.get('TDARR_API_KEY'):
            env['TDARR_API_KEY']='tapi_'+secrets.token_hex(24)
        if not env.get('TDARR_ADMIN_PASS'):
            password = 'placeholder-for-plan' if action=='plan' else prompt(
                'Choose a Tdarr admin password (existing accounts stay unchanged): ',
                'Enter the first Tdarr administrator password.')
            require(password and password.isprintable(), 'Enter a non-empty Tdarr password.')
            env['TDARR_ADMIN_PASS']=password
    else:
        env.pop('TDARR_API_KEY',None)
        env.pop('TDARR_ADMIN_PASS',None)
    if 'SPEEDTEST_KEY' in keys and not env.get('SPEEDTEST_KEY'):
        data = root/'speedtest/current'
        if action=='import' or (action!='plan' and data.is_dir() and any(data.iterdir())):
            key = prompt('Original Speedtest application key (from the old .env): ',
                         'Retained Speedtest data. Restore a backup or supply the original Speedtest application key.')
            env['SPEEDTEST_KEY']=key
        else:
            env['SPEEDTEST_KEY']='base64:'+base64.b64encode(secrets.token_bytes(32)).decode()
    if 'SPEEDTEST_KEY' in keys:
        key=env['SPEEDTEST_KEY']
        require(key.startswith('base64:') and len(base64.b64decode(key[7:],validate=True))==32,
                'Use the saved base64 Speedtest application key.')
    for k in ('PIAUNAME','PIAPASS','MINIO_PASS','DUPLICATI_PASS','SQLITE_PASS','DUPLICATI_KEY'):
        if k not in keys:
            if k != 'DUPLICATI_KEY':
                env.pop(k,None)
            continue
        if action=='plan':
            env.setdefault(k,'placeholder-for-plan')
            continue
        if k=='DUPLICATI_KEY' and not env.get(k):
            if (root/'duplicati').is_dir() or action=='import':
                env[k]=prompt('Existing Duplicati settings encryption key: ',
                              'Enter the original Duplicati settings key.')
                require(env[k],'Original key required.')
            else:
                env[k]=secrets.token_hex(32)
        if not env.get(k) or (edit_secrets and k!='DUPLICATI_KEY'):
            answer=prompt(k+(' [Enter keeps existing]' if env.get(k) else '')+': ',
                          f'Enter the missing application credential ({k}).')
            env[k]=answer or env.get(k,'')
            require(env[k].isprintable() and env[k], 'Missing or unsupported credential')
    if 'MINIO_PASS' in keys:
        require(len(env['MINIO_PASS']) >= 8,'MinIO requires at least 8 characters.')
    validate(env,apps)


def current(apps):
    if not CONFIG.exists():
        require(not CONFIG.is_symlink(), 'Do not link private settings.')
        require(not any((ROOT/x).exists() for x in ['docker-compose.yml','.mediabox_state','.images.json','.mounts.json']),
                'Incomplete or legacy settings found. Restore a verified backup or import into a separate directory.')
        return None
    require(not CONFIG.is_symlink() and CONFIG.stat().st_mode & 0o077 == 0,
            'Private settings required. Import an original Mediabox server into a separate directory.')
    env = read_env(CONFIG)
    return engine.Stack(env,apps,ROOT/'.images.json')


def legacy_env(info,env,apps):
    require(not info['running'], 'Stop the old project before importing.')
    data = read_env(info['env'],legacy=True)
    for key in PATHS:
        if data.get(key):
            path = (info['root']/data[key]).resolve()
            require(path.is_dir(),f'Check legacy path {path}')
            env[key] = str(path)
    for key in ('PIAUNAME','PIAPASS','TZ','PMSTAG','PLEX_GPU','SPEEDTEST_KEY','DUPLICATI_KEY'):
        if data.get(key):
            env[key] = data[key]
    if env['PMSTAG']=='plexpass':
        env['PMSTAG']='beta'
    if 'minio' in info['services']:
        print('Legacy MinIO stays on the original host. Export objects separately. See ECOSYSTEM.md.')
        info['services']=[s for s in info['services'] if s!='minio']
    unknown = set(info['services'])-set(apps)
    require(not unknown,'Map these old service IDs first: '+', '.join(sorted(unknown)))
    return ['seerr' if s in ('overseerr','jellyseerr') else s for s in info['services']]


def restore(path,apps,old,*,confirm=None):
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
    if confirm:
        confirm(f"Restore {path} and start {', '.join(target.ids)}?")
    if old:
        recovery.check_space(ROOT,old.ids)
        engine.snapshot(old,restart=False)
        old.call('down')
    recovery.restore(ROOT,path)
    restored = current(apps)
    integrations.dashboards(ROOT,restored.ids,restored.env)
    if 'MB_STORAGE' in restored.env:
        engine.verify_mounts(restored)
    restored.up()
    print('Restore verified. Check playback and application databases.')


@contextmanager
def locked():
    fd=os.open(ROOT/'.mediabox.lock',os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'r+'):
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('Another Mediabox operation is running.') from None
        yield
