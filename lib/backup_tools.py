"""Catalog schedules, verified exports and recovery on a replacement server."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time

import engine
import project
import recovery
import stacks
import volumes
from settings import PATHS, ROOT, atomic, encode, mount_ids, project_root, read_env, require

POLICY = '.backup-policy.json'
SHARE = '.backup-export'
SNAPSHOT = re.compile(r'(?:auto-)?[0-9]{8}-[0-9]{6}-[a-z0-9_]{8}')
DEFAULT = dict(frequency='off', time='03:00', export=False, lastAttempt='', lastSuccess='',
               lastError='', published='', next='')
FAILED = 'Backup did not finish. Check the job log and free space before retrying.'
INTERRUPTED = 'Backup interrupted. Check the stack and run a manual backup.'


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def _validate(data):
    require(data.get('frequency') in ('off', 'daily', 'weekly') and type(data.get('export')) is bool
            and isinstance(data.get('time'), str)
            and re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]', data['time']),
            'Choose a schedule and a valid UTC time.')


def _next(data, now):
    if data['frequency'] == 'off':
        return ''
    hour, minute = map(int, data['time'].split(':'))
    when = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if when <= now:
        when += timedelta(days=1)
    if data['frequency'] == 'weekly':
        when += timedelta(days=(6 - when.weekday()) % 7)
    return when.isoformat()


def _read(root):
    path = root / POLICY
    require(not path.is_symlink(), 'Check backup policy file.')
    if not path.exists():
        return DEFAULT.copy()
    require(path.is_file() and not path.stat().st_mode & 0o077, 'Check backup policy permissions.')
    data = json.loads(path.read_text())
    require(isinstance(data, dict) and data.keys() == DEFAULT.keys(), 'Invalid backup policy.')
    _validate(data)
    for key in ('next', 'lastAttempt', 'lastSuccess'):
        value = data[key]
        require(value == '' or (isinstance(value, str) and
                datetime.fromisoformat(value).tzinfo == timezone.utc), 'Invalid backup time.')
    require((data['frequency'] == 'off') == (data['next'] == '') and
            data['lastError'] in ('', FAILED, INTERRUPTED) and
            (data['published'] == '' or (isinstance(data['published'], str) and
             SNAPSHOT.fullmatch(data['published']))), 'Invalid backup history.')
    return data


def status(root):
    try:
        return _read(root)
    except (ValueError, OSError, OverflowError):
        return dict(DEFAULT, lastError='Cannot read the backup policy. Check the file and permissions.')


def _save(root, data):
    atomic(root / POLICY, json.dumps(data, sort_keys=True) + '\n')


def _share(root):
    recovery._protect(root, [SHARE])
    folder = root / SHARE
    folder.mkdir(mode=0o700, exist_ok=True)
    folder.chmod(0o700)
    require(all(p.name == 'latest' and p.is_dir() and not p.is_symlink() for p in folder.iterdir()),
            'Unexpected content in the export directory. Check it before sharing snapshots.')
    return folder / 'latest'


def _publish(root, policy, snapshot=None):
    """Only expose a complete verified copy. Never mount live data or backup history."""
    latest = _share(root)
    if latest.exists():
        marker = latest / 'snapshot-id.txt'
        require(policy['published'] and marker.is_file() and not marker.is_symlink()
                and marker.read_text().strip() == policy['published']
                and {p.name for p in latest.iterdir()} == {'manifest.json', 'data', marker.name},
                'Unknown export. Move it aside before publishing another backup.')
        recovery.snapshot_meta(latest)
    with tempfile.TemporaryDirectory(prefix='.publish-', dir=root) as temp:
        previous = Path(temp) / 'previous'
        stage = Path(temp) / 'new'
        if snapshot:
            meta, paths = recovery._load(snapshot)
            (stage / 'data').mkdir(mode=0o700, parents=True)
            recovery._copy(paths, stage / 'data', meta['records'])
            atomic(stage / 'snapshot-id.txt', snapshot.name + '\n')
            atomic(stage / 'manifest.json', json.dumps(meta, sort_keys=True) + '\n')
        if latest.exists():
            latest.rename(previous)
        try:
            if snapshot:
                stage.rename(latest)
        except BaseException:
            if previous.exists():
                previous.rename(latest)
            raise
    policy['published'] = snapshot.name if snapshot else ''


def configure(stack, body):
    root = project_root(ROOT)
    _validate(body)
    require(not body['export'] or 'duplicati' in stack.ids, 'Add Duplicati before sharing backups.')
    data = _read(root)
    if body['export']:
        _share(root)
    elif data['published']:
        _publish(root, data)
    data.update({k: body[k] for k in ('frequency', 'time', 'export')})
    data['next'] = _next(data, _now())
    _save(root, data)
    print('Backup settings saved. Next backup:', data['next'] or 'manual only')


def revoke_removed(old, env):
    if not old or 'duplicati' not in old.ids or 'duplicati' in env['MEDIABOX_SERVICES'].split():
        return
    try:
        root = project_root(ROOT)
        data = _read(root)
        if data['export']:
            if data['published']:
                _publish(root, data)
            data['export'] = False
            _save(root, data)
    except Exception:
        print('Duplicati removed. Check the backup policy and export directory before adding it again.')


def _run(root, data, stack=None, apps=None):
    automatic = stack is None
    now = _now()
    if automatic:
        if not data['next'] or datetime.fromisoformat(data['next']) > now:
            return
        data['next'] = _next(data, now)
    data.update(lastAttempt=now.isoformat(), lastError=INTERRUPTED)
    _save(root, data)
    try:
        if automatic:
            stack = project.current(apps)
            require(stack and stack.env['COMPOSE_PROJECT_NAME'] == stacks.selected(),
                    'Check the scheduled stack identity.')
            engine.check_project(stack.env)
        engine.verify_mounts(stack)
        required, free = recovery.check_space(root, stack.ids)
        if data['export'] and 'duplicati' not in stack.ids:
            if data['published']:
                _publish(root, data)
            data['export'] = False
        if data['export']:
            _share(root)
            require(free >= required * 2 - recovery.RESERVE,
                    'Allow space for a snapshot and a separate Duplicati copy.')
        snapshot = engine.snapshot(stack, automatic=automatic)
        if data['export']:
            _publish(root, data, snapshot)
            print('Verified copy available in Duplicati at /mediabox/latest.')
        if automatic:
            recovery.maintain(root, snapshot)
    except Exception:
        data.update(lastError=FAILED)
        _save(root, data)
        raise
    data.update(lastSuccess=_now().isoformat(), lastError='')
    _save(root, data)


def take(stack):
    root = project_root(ROOT)
    _run(root, _read(root), stack=stack)


def scheduled(apps):
    root = project_root(ROOT)
    _run(root, _read(root), apps=apps)


def _queue_due(gate, busy, submit):
    now = _now()
    for name, root in stacks.catalogs().items():
        due = status(root)['next']
        if due and datetime.fromisoformat(due) <= now:
            with gate:
                if not busy.is_set():
                    submit('scheduled-backup', dict(stack=name, action='scheduled-backup'))
            return


def scheduler(gate, busy, submit):
    """One overdue stack per tick. The worker takes its usual locks and rechecks due time."""
    while True:
        time.sleep(30)
        try:
            _queue_due(gate, busy, submit)
        except Exception as exc:
            print('Backup scheduler could not queue a job:', type(exc).__name__, file=sys.__stderr__)


def _source(root, snapshot):
    require(isinstance(snapshot, str) and SNAPSHOT.fullmatch(snapshot),
            'Choose a completed backup from this stack.')
    path = root / 'backups' / snapshot
    require(path.resolve() == path and path.is_dir(), 'Check the local backup directory.')
    recovery._protect(root, ['backups'])
    meta, paths = recovery._load(path)
    require(meta['project'] == stacks.selected(), 'Choose the original stack name.')
    records = meta.get('records')
    controls = recovery._manifest({k: paths[k] for k in recovery.CONTROLS})
    require(isinstance(records, dict) and all(records.get(k) == v for k, v in controls.items()),
            'Backup control files failed verification.')
    env = read_env(paths['.env'])
    require('MB_STORAGE' in env, 'Use a manager backup. For an older installation choose legacy import.')
    mounts = json.loads(paths['.mounts.json'].read_text())
    require(isinstance(mounts, dict), 'Invalid saved storage record.')
    options = volumes._options(env)
    # Queues can use subdirectories instead of mounting the downloads root.
    folders = {env[k] for k in PATHS if any(Path(p).is_relative_to(env[k]) for p in mounts)}
    for extra in options.get('extra', {}).values():
        folders.update(p for p in extra if p in mounts)
    for pool, members in options.get('members', {}).items():
        if any(member in mounts for member in members):
            folders.update([pool, *members])
    info = dict(snapshot=snapshot, digest=recovery._hash(path / 'manifest.json'),
                project=meta['project'], address=env['IP_ADDRESS'], services=meta['services'],
                folders=sorted(folders), bytes=sum(row[4] for row in records.values() if row[0] == 'file'))
    return info, paths, records, env


def inspect(root, snapshot):
    """Preview just the verified controls. Never return credentials or the raw manifest."""
    return _source(root, snapshot)[0]


def _remap(env, initial, mapping):
    options = volumes._options(env)
    require(env['PUID'] == initial['PUID'] and env['PGID'] == initial['PGID'],
            'Use the same numeric Linux user and group as the original server.')
    for key in ('COMPOSE_PROJECT_NAME', 'IP_ADDRESS', 'CIDR_ADDRESS', 'HOSTNAME', 'DOCKERGRP'):
        env[key] = initial[key]
    require(len(set(mapping.values())) == len(mapping), 'Choose a separate folder for each location.')
    for value in mapping.values():
        path = volumes._path(value)
        volumes._approved(path)
        require(path.is_dir() and path.resolve() == path, f'Mount the original data at {path} first.')
    for key in PATHS:
        old = env[key]
        if old in mapping and options.get('optimized'):
            require(Path(old).name == Path(mapping[old]).name,
                    'Keep the original folder names for optimized imports.')
        env[key] = mapping.get(old, initial[key])
    options['extra'] = {key: [mapping[p] for p in paths if p in mapping]
                        for key, paths in options.get('extra', {}).items()}
    options['members'] = {mapping[k]: [mapping[p] for p in members]
                          for k, members in options.get('members', {}).items() if k in mapping}
    env.update(MB_STORAGE=json.dumps(options), MB_SHARED='[]', PLEX_GPU='none', JELLYFIN_GPU='none')
    for key in ('MB_DISKS', 'MB_DEVICE_IDS'):
        env.pop(key, None)
    mounts = mount_ids(env)
    require(all(Path(p).is_dir() for p in mounts), 'Reconnect the original libraries and queue folders first.')
    return mounts


def recover(body, apps, initial):
    """Rebind a trusted snapshot to an empty catalog. Keep its locked images and credentials."""
    root = project_root(ROOT)
    require(body.get('confirmed') is True, 'Confirm that the original server is offline.')
    require(not project.current(apps) and initial['COMPOSE_PROJECT_NAME'] == stacks.selected(),
            'Recovery needs an empty stack with the original name.')
    info, paths, records, env = _source(root, body.get('snapshot'))
    require(body.get('digest') == info['digest'], 'Backup changed. Preview it again.')
    require(not any((root / k).exists() or (root / k).is_symlink() for k in (*paths, SHARE, POLICY)),
            'Recovery stopped. Preserve the existing app data and use a clean stack.')
    mapping = body.get('folders')
    require(isinstance(mapping, dict) and set(mapping) == set(info['folders'])
            and all(isinstance(v, str) for v in mapping.values()), 'Map every storage folder.')
    require(recovery._manifest(paths) == records, 'Snapshot verification failed.')
    mounts = _remap(env, initial, mapping)
    target = engine.Stack(env, apps, paths['.images.json'])
    require(target.ids == info['services'], 'Backup services changed. Review the catalog.')
    engine.check_project(env, new=True)
    engine.check_hardware(env, target.ids, profile_root=paths['.env'].parent)
    model = target.model()
    engine.check_ports(model)
    recovery._space(root, info['bytes'], len(records))
    target.call('pull', '--policy', 'missing')
    require(mount_ids(env, mounts) == mounts, 'Storage changed while retrieving images.')
    with tempfile.TemporaryDirectory(prefix='.rebind-', dir=root) as temp:
        controls = {k: Path(temp) / k for k in ('.env', '.mounts.json')}
        atomic(controls['.env'], encode(env))
        atomic(controls['.mounts.json'], json.dumps(mounts) + '\n')
        # The original inventory still covers each app and its exact image lock.
        recovery._install(root, {**paths, **controls}, False, {**records, **recovery._manifest(controls)})
    restored = project.current(apps)
    try:
        engine.verify_mounts(restored)
        engine.prepare_paths(model, env)
        engine.verify_mounts(restored)
        restored.up()
    except Exception:
        # Keep all restored data. An app may already have written to it.
        print('Data restored. Check the failed startup before starting the stack again.')
        restored.call('down')
        raise
    print('Recovery complete. Check app logins and paths, then review sharing and backup schedules.')
