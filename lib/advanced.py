"""Installer guidance and allowlisted host adaptations for optional applications."""
import errno
import hashlib
import json
from pathlib import Path
import re
import secrets
import shutil
import socket

if __package__:
    from .settings import SOURCE, ADMIN_KEYS, GENERATED, atomic, children, require
else:
    from settings import SOURCE, ADMIN_KEYS, GENERATED, atomic, children, require

# Rough planning headroom in MiB for a small installation, including private helpers.
# Excludes user data, backups, accelerated processing and simultaneous transcodes.
BUDGET = {'immich': (6144,12288), 'paperless': (2048,5120), 'tracearr': (2048,6144),
          'duplicati': (384,1024),
          'paperless-office': (2048,4096), 'syncthing': (384,512),
          'calibre-web-automated': (1536,4096), 'mealie': (1024,2048),
          'dispatcharr': (1536,4096), 'scrutiny': (768,2048), 'gotify': (128,256),
          'gluetun': (512,1024), 'tailscale': (128,384), 'unpackerr': (128,256),
          'filebrowser-quantum': (256,512), 'jellyfin': (1024,2048),
          'plex': (1024,2048), 'emby': (1024,2048), 'tdarr': (2048,4096)}
FLEXIBLE = set(BUDGET)-{'jellyfin','plex','emby','tdarr','tailscale','syncthing','paperless-office'}
PORT = re.compile(r"""^\s*-\s*['"]?(\$\{IP_ADDRESS\}|127\.0\.0\.1):(\d+):(\d+)(?:/tcp)?['"]?\s*$""", re.M)
DISK = re.compile(r'(?:sd[a-z]+|nvme\d+n\d+|hd[a-z]+|vd[a-z]+|xvd[a-z]+)')


def resources(ids, apps, root, warnings):
    ram, disk = map(sum,zip(*(BUDGET.get(s,(384,1024)) for s in ids if not apps[s].get('internal'))))
    available = None
    try:
        mem = Path('/proc/meminfo').read_text()
        available = int(re.search(r'MemTotal:\s+(\d+)',mem)[1])//1024
    except (OSError,TypeError):
        pass
    free = shutil.disk_usage(root).free//(1024**2)
    if available and ram > available:
        warnings.append('Estimated memory exceeds installed RAM. Start with fewer applications.')
    if free < disk:
        warnings.append('Low disk space for this selection. Allow extra space for data and backups.')
    return dict(memory=ram,storage=disk,installedMemory=available,freeStorage=free)


def configure(env, ids, apps, root):
    for name in ids:
        for key in set(apps[name].get('config_requires','').split(',')) & ADMIN_KEYS:
            require(len(env.get(key,''))>=12, f'Choose at least 12 characters for {name}.')
            if key=='SYNCTHING_PASS':
                require(len(env[key].encode())<=72,'Syncthing passwords can use up to 72 UTF-8 bytes.')
        keys = set(apps[name].get('generated','').split(',')) & GENERATED
        if not keys:
            continue
        # A first boot may initialize the database and then fail a health check.
        # Keep the pending secrets across retries until the settings commit succeeds.
        pending = root/f'.pending-{name}.json'
        require(not pending.is_symlink(), 'Check the pending configuration path.')
        if pending.exists() and not keys.intersection(env):
            saved = json.loads(pending.read_text())
            require(set(saved)==keys and not pending.stat().st_mode & 0o077, 'Invalid pending credentials.')
            env.update(saved)
        if not keys <= env.keys():
            folders = [root/s for s in [name,*children(name,apps)]]
            require(not keys.intersection(env) and not any(p.is_symlink() or
                    (p.is_dir() and any(p.iterdir())) for p in folders),
                    f'Restore the original {name} backup before reusing existing data.')
            env.update({key: secrets.token_hex(32) for key in keys})
        require(all(re.fullmatch('[0-9a-f]{64}',env[key]) for key in keys),'Invalid generated credentials.')
    if 'scrutiny' not in ids or not env.get('MB_DISKS'):
        env.pop('MB_DISKS',None)
        env.pop('MB_DEVICE_IDS',None)
    else:
        selected = disk_names(env)
        present = devices()
        require(set(selected)<=present.keys(), 'Select disks that are currently connected.')
        saved = json.loads(env.get('MB_DEVICE_IDS','{}'))
        require(all(saved.get(d,present[d])==present[d] for d in selected),
                'Disk identity changed. Remove it from monitoring and review again.')
        env['MB_DEVICE_IDS'] = json.dumps({d:present[d] for d in selected},sort_keys=True)


def pending_keys(root, env, apps, previous, *, done=False):
    for name in env['MEDIABOX_SERVICES'].split():
        keys = set(apps[name].get('generated','').split(',')) & GENERATED
        if keys and not keys <= previous.keys():
            path = root/f'.pending-{name}.json'
            if done:
                path.unlink(missing_ok=True)
            else:
                atomic(path,json.dumps({k:env[k] for k in keys}))


def devices(sysfs=Path('/sys/block')):
    out = {}
    for path in sysfs.glob('*'):
        if DISK.fullmatch(path.name):
            try:
                label = next((p for p in (path/'wwid',path/'device/wwid',path/'device/serial') if p.is_file()),None)
                identity = label.read_text() if label else str(path.resolve())+':'+(path/'size').read_text()
                out[path.name] = hashlib.sha256(identity.encode()).hexdigest()
            except OSError:
                continue
    return out


def disk_names(env):
    names = env['MB_DISKS'].split(',') if env.get('MB_DISKS') else []
    require(len(set(names))==len(names) and all(DISK.fullmatch(d) for d in names),'Check monitoring devices.')
    return names


def check_devices(env):
    names = disk_names(env)
    if names:
        saved = json.loads(env.get('MB_DEVICE_IDS','{}'))
        present = devices()
        require(all(d in saved and present.get(d)==saved[d] for d in names),
                'Monitoring disk missing or replaced. Review the selection.')


def binding(name, env):
    raw = (SOURCE/'modules'/f'{name}.yml').read_text()
    host, published, target = PORT.findall(raw)[0]
    return (env['IP_ADDRESS'] if host.startswith('$') else host, int(published), int(target))


def allocate(env, ids, before, warnings):
    """Only move a new, single HTTP endpoint. Keep the bind address and container port."""
    saved = json.loads(env.get('MB_PORTS','{}'))
    moves = {s:p for s,p in saved.items() if s in ids and s in FLEXIBLE}
    reserved = set()
    for name in ids:
        if name in FLEXIBLE and name not in before:
            continue
        for host,port,_ in PORT.findall((SOURCE/'modules'/f'{name}.yml').read_text()):
            reserved.add((env['IP_ADDRESS'] if host.startswith('$') else host,moves.get(name,int(port))))
    for name in ids:
        if name not in FLEXIBLE or name in before:
            continue
        host, default, _ = binding(name,env)
        for port in range(default, min(default+101,65536)):
            if (host,port) in reserved:
                continue
            try:
                with socket.socket() as sock:
                    sock.bind((host,port))
            except OSError as exc:
                if exc.errno==errno.EADDRINUSE:
                    continue
                raise
            reserved.add((host,port))
            if port!=default:
                moves[name]=port
                warnings.append(f'{name} will use port {port} because {default} is busy. Home will use the new link.')
            break
        else:
            raise ValueError(f'No available web port for {name}.')
    if moves:
        env['MB_PORTS']=json.dumps(moves,sort_keys=True)
    else:
        env.pop('MB_PORTS',None)


def overlays(env, ids):
    rows = {}
    for name, port in json.loads(env.get('MB_PORTS','{}')).items():
        require(name in FLEXIBLE and name in ids and type(port)==int and 1024<=port<=65535,
                'Invalid web port override.')
        host, _, target = binding(name,env)
        if name=='gluetun':
            target=port  # qBittorrent validates the host port to protect its web session.
        rows[name] = f'    ports: !override ["{host}:{port}:{target}"]\n'
        if name=='gluetun':
            rows[name] += f'    environment: {{FIREWALL_INPUT_PORTS: "{port}"}}\n'
            rows['gluetun-qbit'] = f'    environment: {{WEBUI_PORT: "{port}"}}\n'
    disks = disk_names(env)
    if disks:
        require('scrutiny-collector' in ids,'Select Scrutiny before sharing disks.')
        caps = ['SYS_RAWIO']+(['SYS_ADMIN'] if any(d.startswith('nvme') for d in disks) else [])
        rows['scrutiny-collector'] = (
            '    environment: {COLLECTOR_RUN_STARTUP: "true"}\n'
            '    cap_add: '+json.dumps(caps)+'\n'
            '    devices: '+json.dumps([f'/dev/{d}:/dev/{d}:r' for d in disks])+'\n'
            '    volumes: [{type: bind, source: /run/udev, target: /run/udev, read_only: true, bind: {create_host_path: false}}]\n')
    return rows


def compatibility(model, apps, root):
    for name, svc in model.items():
        owner = apps[name].get('internal')
        if owner:
            require(owner in model and not svc.get('ports'), f'Check the private service for {owner}.')
        if name in ('immich-db','paperless-db','tracearr-db'):
            tag = svc['image'].rsplit(':',1)[-1]
            match = re.match(r'(?:pg)?(\d+)',tag)
            data = root/name
            require(match and not data.is_symlink(), f'Check the pinned database for {name}.')
            for version in [data/'PG_VERSION', *data.glob('*/docker/PG_VERSION')]:
                if version.is_file():
                    require(version.resolve()==version and version.read_text().strip()==match[1],
                            f'{owner} needs a database migration before this update. Existing data was left in place.')
