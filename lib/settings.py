"""Read settings as data. No shell expansion, source or eval."""
import ipaddress
import json
import os
import re
from contextvars import ContextVar
import socket
import subprocess
import tempfile
from pathlib import Path

SOURCE = Path(__file__).resolve().parent.parent
ROOT = Path(os.environ.get("MB_ROOT", SOURCE))
# Keep each request and background job in its own catalog directory.
# The default root is also used by offline validation and recovery utilities.
PROJECT = ContextVar("project", default=None)


def project_root(default):
    return PROJECT.get() or default


PATHS = dict(DLDIR='downloads', TVDIR='tv', MOVIEDIR='movies', MUSICDIR='music', MISCDIR='misc')
CLIENTS = ('qbittorrentvpn', 'delugevpn', 'sabnzbd', 'nzbget', 'gluetun-qbit')
EXCLUSIVE = (('seerr','overseerr'),)
KEYS = set(PATHS) | set(('IP_ADDRESS CIDR_ADDRESS PUID PGID DOCKERGRP HOSTNAME TZ PMSTAG PLEX_GPU '
                        'PIAUNAME PIAPASS MEDIABOX_VERSION MEDIABOX_SERVICES COMPOSE_PROJECT_NAME '
                        'DUPLICATI_KEY DUPLICATI_PASS SQLITE_PASS SPEEDTEST_KEY MINIO_PASS '
                        'TDARR_API_KEY TDARR_ADMIN_PASS JELLYFIN_GPU JELLYFIN_NEW BACKUP_KEEP MB_STORAGE MB_SHARED MB_REGION').split())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def atomic(path, text):
    with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def encode(env):
    require(set(env) <= KEYS, 'Unknown settings key')
    return ''.join(k + '=' + json.dumps(str(v), ensure_ascii=False) + '\n'
                   for k, v in sorted(env.items()))


def read_env(path, legacy=False):
    require(path.is_file() and not path.is_symlink(), f'Missing or unsafe settings file {path}')
    env = {}
    for line in path.read_text().splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        key, sep, val = line.partition('=')
        if legacy and key not in KEYS:
            continue
        require(sep and key in KEYS and key not in env, 'Invalid or duplicate settings key')
        if legacy:
            if len(val) >= 2 and val[0] == val[-1] and val[0] in "'\"":
                val = val[1:-1]
        else:
            val = json.loads(val)
        require(isinstance(val, str) and all(c.isprintable() for c in val), 'Unsupported settings value')
        env[key] = val
    return env


def catalog(root=SOURCE):
    result = {}
    for path in sorted((root / 'modules').glob('*.yml')):
        meta = dict(re.findall(r'^# ([\w-]+):[ \t]*(.*)$', path.read_text(), re.M))
        if 'variant-of' in meta:
            continue
        require(meta.get('module') == path.stem and re.fullmatch('[a-z0-9_-]+', path.stem),
                f'Invalid module {path.name}')
        result[path.stem] = meta
    return result


def public(apps):
    return {name: meta for name,meta in apps.items() if not meta.get('internal')}


def children(owner, apps):
    return [name for name,meta in apps.items() if meta.get('internal') == owner]


GENERATED = {key for meta in catalog().values() for key in meta.get('generated','').split(',') if key}
ADMIN_KEYS = {'GOTIFY_PASS','QUANTUM_PASS','UNPACKERR_PASS','SYNCTHING_PASS'}
if __package__:
    from . import network_tools
else:
    import network_tools
KEYS.update(GENERATED, ADMIN_KEYS, network_tools.KEYS, {'MB_PORTS','MB_DISKS','MB_DEVICE_IDS'})


def resolve(selected, apps):
    out = list(dict.fromkeys(selected))
    require(out, 'Select at least one service.')
    for name in out:
        require(name in apps, f'Unknown service {name}')
        require(apps[name].get('risk') != 'blocked', f'{name} needs a supported replacement.')
        for dep in apps[name].get('depends', '').split(','):
            dep = dep.strip()
            if dep and dep != '(none)' and dep not in out:
                out.append(dep)
    for a,b in EXCLUSIVE:
        require(not {a,b} <= set(out), f'Choose only one of {a} and {b}.')
    return out


def addresses():
    cmd = subprocess.run(['ip','-j','-4','address','show','up'], capture_output=True, text=True)
    require(cmd.returncode == 0, 'Cannot inspect network interfaces. Check iproute2 access.')
    addrs = {}
    for row in json.loads(cmd.stdout):
        if not row.get('ifname') or row['ifname'].startswith(('docker','br-','veth')):
            continue
        for a in row.get('addr_info', []):
            if a.get('scope') == 'global' and a.get('local') and 'prefixlen' in a:
                ip = a['local']
                addrs[ip] = str(ipaddress.ip_interface(f"{ip}/{a['prefixlen']}").network)
    require(addrs, 'No active LAN IPv4 address found.')
    return addrs


def defaults(root, ip, network):
    tz = Path('/etc/timezone')
    zone = tz.read_text().strip() if tz.is_file() else 'UTC'
    local = str(Path('/etc/localtime').resolve())
    if '/zoneinfo/' in local:
        zone = local.split('/zoneinfo/')[-1]
    import grp
    try:
        gid = grp.getgrnam('docker').gr_gid
    except KeyError:
        gid = os.getgid()
    return dict(MEDIABOX_VERSION='3', COMPOSE_PROJECT_NAME='mediabox', IP_ADDRESS=ip,
                CIDR_ADDRESS=network, PUID=str(os.getuid()), PGID=str(os.getgid()),
                DOCKERGRP=str(gid), HOSTNAME=socket.gethostname(), TZ=zone,
                PMSTAG='latest', PLEX_GPU='none',
                **{k:str(root/'content'/v) for k,v in PATHS.items()})


def validate(env, apps):
    require(env.get('MEDIABOX_VERSION') == '3', 'Import legacy installs into a separate clean checkout.')
    require(re.fullmatch('[a-z0-9][a-z0-9_-]*', env.get('COMPOSE_PROJECT_NAME','')), 'Invalid project name')
    for key in ('PLEX_GPU', 'JELLYFIN_GPU'):
        require(env.get(key,'none') in ('none','intel','amd','nvidia'), f'Invalid {key} setting')
    require(env.get('PMSTAG') in ('public','latest','beta'), 'Invalid Plex channel')
    require(ipaddress.IPv4Address(env['IP_ADDRESS']) in ipaddress.IPv4Network(env['CIDR_ADDRESS']), 'Invalid LAN')
    selected = env['MEDIABOX_SERVICES'].split()
    require(resolve(selected, apps) == selected, 'Incomplete dependency list')
    for key in ['PUID','PGID','DOCKERGRP']:
        require(env[key].isdigit(), 'Invalid system identifier')
    for name in selected:
        owner = apps[name].get('internal')
        require(not owner or (owner in selected and name in resolve([owner],apps)), 'A helper needs its owning app.')
        for key in re.findall(r'[A-Z][A-Z0-9_]+', apps[name].get('config_requires','')+','+apps[name].get('generated','')):
            require(env.get(key), f'{name} needs {key}')
    for key in PATHS:
        p = Path(env[key])
        require(p.is_absolute() and '..' not in p.parts and ':' not in str(p)
                and p.resolve() != Path('/') and not any(c in env[key] for c in '\r\n'),
                f'Invalid absolute media directory for {key}')
    return selected


def mount_ids(env, previous=None):
    import volumes
    return volumes.mount_ids(env,previous)
