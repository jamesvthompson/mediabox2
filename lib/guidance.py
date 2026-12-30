"""Small, per-stack setup records and administrator-only readiness checks."""
from concurrent.futures import ThreadPoolExecutor
import datetime
import hashlib
import json
import os
import re
import subprocess
import time

import engine
import hardware
import integrations
import volumes
from settings import atomic, require


def read(path):
    try:
        if not path.is_symlink() and path.stat().st_size < 65536:
            data = json.loads(path.read_text())
            if isinstance(data, dict):
                return data
    except (OSError, ValueError):
        pass
    return {}


def readiness(env, ids, warnings):
    hardware.preflight(env, ids, lambda: json.loads(
        engine.run(['docker','info','--format','{{json .Runtimes}}'], capture=True)))
    cores = len(os.sched_getaffinity(0)) if hasattr(os, 'sched_getaffinity') else os.cpu_count()
    if cores and cores < 2 and (len(ids) >= 4 or set(ids) & {'immich','paperless','tdarr','plex','jellyfin'}):
        warnings.append('Only one logical CPU is available. Indexing and video conversion may be slow.')
    return dict(cpus=cores, gpu=next((hardware.mode(env, app) for app in ids
                                     if hardware.mode(env, app) != 'none'), 'none'))


def can_link(ids):
    return bool(set(ids) & {'sonarr','radarr'})


def _steps(ids):
    """Only repeat playback or integration checks when their app selection changes."""
    players = sorted(set(ids) & volumes.PLAYERS)
    steps = dict.fromkeys(players + sorted(set(ids) - volumes.PLAYERS), True)
    if can_link(ids):
        steps['connections'] = sorted(ids)
    if ids:
        steps['backups'] = True
    if players:
        steps['playback'] = players
    return steps


def tasks(root, ids):
    completed = read(root/'.setup.json')
    return {key: completed.get(key) == value for key, value in _steps(ids).items()}


def record(root, ids, key, done):
    allowed = _steps(ids)
    require(isinstance(key,str) and key in allowed and type(done) is bool, 'Choose an installed setup step.')
    completed = tasks(root, ids)
    completed[key] = done
    atomic(root/'.setup.json', json.dumps({k:v for k,v in allowed.items() if completed[k]}, sort_keys=True))


def connect(root, ids, env, apply=False, automatic=False):
    """Retry a starting app briefly. Never make successful deployment depend on linking."""
    for attempt in range(3 if automatic else 1):
        if attempt:
            time.sleep(3 * attempt)
        rows = integrations.connect(root, ids, env, apply=apply)
        if not any(row.startswith('Review:') for row in rows):
            break
    for row in rows:
        print(row)
    if can_link(ids):
        pending = any(row.startswith(('Plan:', 'Review:')) or
                      'select this client and enter' in row for row in rows)
        record(root, ids, 'connections', not pending)


def _remote_digest(image):
    try:
        result = subprocess.run(['docker','buildx','imagetools','inspect', image], check=True,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=18, text=True)
        match = re.search(r'^Digest:\s+(sha256:[0-9a-f]{64})\s*$', result.stdout, re.M)
        return match.group(1) if match else ''
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return ''


def scan(stack, apps):
    model = engine.Stack(stack.env, apps).model()
    pinned = json.loads(stack.lock.read_text())['services']
    changed, unknown = set(), set()
    # Fetch registry metadata only. No image pulls or service changes.
    with ThreadPoolExecutor(max_workers=3) as pool:
        for name, digest in zip(stack.ids, pool.map(_remote_digest, (model[s]['image'] for s in stack.ids))):
            owner = apps[name].get('internal') or name
            if not digest:
                unknown.add(owner)
            elif pinned[name]['image'].split('@')[-1] != digest:
                changed.add(owner)
    data = dict(changed=sorted(changed),unknown=sorted(unknown),
                lock=hashlib.sha256(stack.lock.read_bytes()).hexdigest(),
                checked=datetime.datetime.now(datetime.timezone.utc).isoformat())
    atomic(stack.lock.parent/'.updates.json', json.dumps(data))
    print('New images:', ', '.join(sorted(changed)) or 'none found')
    if unknown:
        print('Could not check:', ', '.join(sorted(unknown)))


def updates(root, installed):
    data = read(root/'.updates.json')
    try:
        if data.get('lock') == hashlib.sha256((root/'.images.json').read_bytes()).hexdigest():
            return dict(checked=data['checked'], **{k:[n for n in installed if n in data[k]]
                                                  for k in ('changed','unknown')})
    except (OSError, KeyError, TypeError):
        pass
    return dict(checked='', changed=[], unknown=[])


def notices(apps, paused, disk, policy, images, latest, manager):
    result = []
    failed = [a['name'] for a in apps if a['selected'] and a['id'] not in paused
              and (a['status'] != 'running' or a['health']=='unhealthy')]
    if failed:
        result.append('Check stopped or unhealthy apps — ' + ', '.join(failed))
    if disk.free < max(disk.total * .05, 2 * 1024**3):
        result.append('Storage is running low. Free space before the next backup.')
    if policy.get('lastError'):
        result.append('Backup failed. Check your backup settings and available space.')
    if latest and latest['status']=='failed':
        result.append('A task failed. Open the latest task for details.')
    if images['changed']:
        result.append('Updated images available for ' + ', '.join(images['changed']) + '.')
    if manager.get('prepared'):
        result.append('A reviewed manager update is ready to install.')
    return result


def diagnostics(state):
    """Never export free-form messages, usernames, host details, paths or credentials."""
    return dict(format=1, installed=state['installed'], freeGiB=state['space']['free']//1024**3,
                apps=[dict(id=a['id'], status=a['status'], health=a['health'])
                      for a in state['apps'] if a['selected']],
                issues=len(state['issues']), alerts=len(state['alerts']),
                backupCount=len(state['backups']), backupFailed=bool(state['backupPolicy'].get('lastError')),
                jobs=[dict(action=j['action'],status=j['status']) for j in state['jobs']
                      if j['stack']==state['project']][:5])
