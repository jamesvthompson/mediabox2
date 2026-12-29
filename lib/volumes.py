"""Plan media binds and verify host storage from the Docker worker."""
import json
import os
import re
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path

if __package__:
    from . import advanced
    from .settings import CLIENTS, PATHS, ROOT, project_root, SOURCE, require
else:
    import advanced
    from settings import CLIENTS, PATHS, ROOT, project_root, SOURCE, require

HOSTINFO = Path('/host/mountinfo')
UUIDS = Path('/host/uuid')
PLAYERS = {'plex', 'emby', 'jellyfin'}
MANAGERS = {'sonarr': 'TVDIR', 'radarr': 'MOVIEDIR', 'lidarr': 'MUSICDIR'}
LIBRARIES = set(PATHS) - {'DLDIR'}
MEDIA = re.compile(r'\$\{([A-Z]+DIR)\}(/[^:]*)?:([^:]+)(:ro)?$')
SYNC_PAIR = {'filebrowser-quantum','syncthing'}
BROAD = {Path(p) for p in ('/home', '/media', '/run/media', '/mnt', '/srv', '/tmp', '/opt')}


def _path(value):
    require(isinstance(value, str) and value.isprintable() and not set(value) & set('$:\\'),
            'Use a plain absolute media path.')
    path = Path(value)
    require(path.anchor == '/' and path != Path('/') and str(path) == value.rstrip('/')
            and not any(part.startswith('.') for part in path.parts),
            f'Invalid directory {value}. Avoid relative paths, hidden folders and links.')
    return path


def _roots():
    roots = json.loads(os.environ.get('MB_ROOTS', '[]'))
    require(isinstance(roots, list), 'Invalid storage root list.')
    return [project_root(ROOT)/'content', *map(_path, roots)]


def _approved(path, browsing=False):
    roots = [r for r in _roots() if path.is_relative_to(r)]
    require(roots and not project_root(ROOT).is_relative_to(path)
            and (not path.is_relative_to(project_root(ROOT)) or path.is_relative_to(project_root(ROOT)/'content'))
            and (browsing or (path not in BROAD and path.parent != Path('/home'))),
            f'Choose an approved media directory for {path}.')
    return max(roots, key=lambda r: len(r.parts))


def _options(env):
    data = json.loads(env.get('MB_STORAGE', '{}'))
    require(isinstance(data, dict) and set(data) <= {'enabledPaths','extra','optimized','members'},
            'Invalid storage options.')
    enabled = data.get('enabledPaths', list(LIBRARIES))
    require(isinstance(enabled, list) and all(isinstance(k,str) and k in PATHS for k in enabled),
            'Invalid library selection.')
    require(isinstance(data.get('optimized', False), bool), 'Invalid optimization option.')
    for name in ('members', 'extra'):
        mapping = data.get(name, {})
        require(isinstance(mapping, dict), f'Check {name} storage options.')
        for key, values in mapping.items():
            if name == 'extra':
                require(key in LIBRARIES, 'Extra locations are for playback libraries.')
            else:
                _path(key)
            require(isinstance(values, list), f'List the paths for {key}.')
            paths = [_path(v) for v in values]
            require(len(set(paths)) == len(paths), f'Duplicate path in {key}.')
    return data


def manager_path(env, key):
    if _options(env).get('optimized'):
        return '/data/' + Path(env[key]).name
    return '/' + PATHS[key]


def queue_root(env):
    return '/data/downloads' if _options(env).get('optimized') else '/data'


def numbered_paths(target, count):
    return [target] + [f'{target}-{n}' for n in range(2, count+2)]


def player_paths(env, name):
    """Return only the container folders available to this player, even when a disk is offline."""
    require(name in PLAYERS, 'Choose a media player.')
    opts = _options(env)
    paths = []
    for spec in _templates(name):
        match = MEDIA.fullmatch(spec)
        if match and match[1] in opts.get('enabledPaths', LIBRARIES):
            count = len(opts.get('extra', {}).get(match[1], []))
            paths.extend(numbered_paths(match[3], count))
    return paths


def _templates(name):
    """Read the catalog's single-quoted short binds. Fail closed on schema changes."""
    require(re.fullmatch('[a-z0-9_-]+',name), 'Unknown service.')
    text = (SOURCE/'modules'/(name+'.yml')).read_text()
    if not re.search(r'\$\{[A-Z]+DIR\}',text):
        return []
    block = re.search(r"^    volumes:\n((?:      [^\n]+\n?)+)", text, re.M)
    specs = re.findall(r"^      - '([^'\n]+)'$", block[1], re.M) if block else []
    require(block and len(specs) == len(block[1].splitlines())
            and sum(bool(MEDIA.fullmatch(s)) for s in specs) == len(re.findall(r'\$\{[A-Z]+DIR\}', text)),
            f'Review the storage template for {name}.')
    return specs


class _Plan:
    """The same set of paths drives preview, Compose, mount checks and creation."""
    def __init__(self, env, ids):
        self.options = opts = _options(env)
        self.paths, self.services = {}, {}
        self.keys, self.probes, self.warnings = set(), set(), []
        if SYNC_PAIR <= set(ids):
            self.warnings.append('FileBrowser Quantum users with access to Shared can edit synced files. '
                                 'Deletions can reach every paired device.')
        enabled = set(opts.get('enabledPaths', LIBRARIES))
        extra = opts.get('extra', {})
        dl = _path(env['DLDIR'])
        libraries = {_path(env[k]) for k in LIBRARIES}
        libraries.update(_path(p) for group in extra.values() for p in group)
        narrow = any(p.is_relative_to(dl) for p in libraries)
        optimized = opts.get('optimized')
        for name in ids:
            specs = _templates(name)
            if not specs:
                continue
            self.services[name] = []
            common = optimized and name in MANAGERS
            for spec in specs:
                match = MEDIA.fullmatch(spec)
                if not match:
                    require('DIR}' not in spec, f'Unsupported media bind in {name}.')
                    self.services[name].append(spec)
                    continue
                key, sub, target, ro = match.groups()
                if name in PLAYERS | {'tdarr','tdarr-node','bazarr'} and key not in enabled:
                    continue
                self.keys.add(key)
                path = _path(env[key]) / (sub or '').lstrip('/')
                if common:
                    if key != 'DLDIR':
                        require(path.parent == dl.parent, f'Place {key} beside downloads for optimized imports.')
                        self.probes.add(path)
                    else:
                        self.bind(name, dl.parent, '/data')
                    self.need(path, True)
                elif key == 'DLDIR' and not sub:
                    if name in CLIENTS and target == '/data':
                        target = queue_root(env)
                    for child in ('completed','incomplete'):
                        if narrow:
                            self.bind(name, dl/child, target+'/'+child)
                        else:
                            self.need(dl/child, True)
                    if not narrow:
                        self.bind(name, dl, target)
                else:
                    self.bind(name, path, target, bool(ro))
                    if optimized and key == 'DLDIR' and target == '/data/completed':
                        self.bind(name, path, queue_root(env)+'/completed', bool(ro))
                    if name in PLAYERS:
                        additional = extra.get(key, [])
                        for value, destination in zip(additional, numbered_paths(target, len(additional))[1:]):
                            require(_path(value) != path, f'Remove duplicate library {value}.')
                            self.bind(name, _path(value), destination, True)
        if 'DLDIR' in self.keys:
            for p in libraries:
                require(not dl.is_relative_to(p) and not p.is_relative_to(dl/'completed')
                        and not p.is_relative_to(dl/'incomplete'),
                        f'Keep download queues separate from libraries including {p}.')
            if narrow:
                self.warnings.append('Downloads contain library folders. Only completed and incomplete '
                                     'are shared. Check queue paths and resume settings before switching.')
            if optimized:
                require(dl.name == 'downloads' and not narrow,
                        'Choose a dedicated downloads folder beside the libraries for optimized imports.')
                self.warnings.append('Optimized paths use /data/downloads. Check existing queues and '
                                     'category paths. Managers can write throughout the shared parent folder.')

    def need(self, path, writable):
        _approved(path)
        self.paths[path] = writable or self.paths.get(path, False)

    def bind(self, name, path, target, readonly=False):
        self.need(path, not readonly)
        self.services[name].append(dict(type='bind', source=str(path), target=target,
                                       read_only=readonly, bind=dict(create_host_path=False)))


def used(env, ids):
    return _Plan(env, ids).keys


def warnings(env):
    return _Plan(env, env['MEDIABOX_SERVICES'].split()).warnings


def override(env, ids):
    if 'MB_STORAGE' not in env:
        return ''
    rows = []
    extra = advanced.overlays(env,ids)
    if SYNC_PAIR <= set(ids):
        # Expose only the paired folder, never the Syncthing configuration or
        # the contents of an existing default sync folder.
        name = 'filebrowser-quantum'
        extra[name] = extra.get(name,'') + (
            '    volumes: [{type: bind, source: ./syncthing/Shared, target: /srv/Shared, '
            'bind: {create_host_path: false}}]\n')
    for name, binds in _Plan(env, ids).services.items():
        rows.append(f"  {name}:\n    restart: 'no'\n    volumes: !override {json.dumps(binds)}\n"+extra.pop(name,''))
    rows.extend(f"  {name}:\n{data}" for name,data in extra.items())
    return 'services:\n' + ''.join(rows) if rows else ''


def _decode(text):
    return re.sub(r'\\([0-7]{3})', lambda m: chr(int(m[1],8)), text)


def _mounts():
    require(HOSTINFO.is_file() or os.getenv('MB_WORKER') != '1',
            'Host mount information is unavailable. Recreate the worker with its mount table.')
    info = HOSTINFO if HOSTINFO.exists() else Path('/proc/self/mountinfo')
    uuids = {}
    if UUIDS.is_dir():
        for path in UUIDS.iterdir():
            if path.is_symlink():
                uuids[Path(os.readlink(path)).name] = path.name
    result = {}
    for line in info.read_text().splitlines():
        before, after = line.split(' - ', 1)
        fields = before.split()
        target = Path(_decode(fields[4]))
        fs, source, flags = after.split()[:3]
        source = _decode(source)
        uuid = uuids.get(Path(source).name) if source.startswith('/dev/') else None
        result[target] = dict(dev=fields[2], fs=fs, source=uuid or source, root=_decode(fields[3]),
                              readonly='ro' in fields[5].split(',') + flags.split(','),
                              pool='mergerfs' in fs.lower() or 'mergerfs' in source.lower())
    require(Path('/') in result, 'Host mount information is unavailable.')
    return result


def _branches(target):
    # mergerfs exposes this virtual file for runtime options on supported builds.
    for attr in ('user.mergerfs.branches','user.mergerfs.srcmounts'):
        try:
            value = os.getxattr(target/'.mergerfs',attr,follow_symlinks=False).decode()
        except OSError:
            continue
        if value:
            return {_path(entry.split('=')[0]) for entry in value.split(':') if entry}
    return set()


def _existing(path):
    base = _approved(path, browsing=True)
    try:
        require(path.resolve() == path, f'Choose a real folder without links: {path}')
    except (OSError, RuntimeError) as exc:
        raise ValueError(f'Cannot resolve {path}') from exc
    existing = path
    while not existing.exists():
        require(existing != existing.parent and not existing.is_symlink(), f'Check {path}.')
        existing = existing.parent
    require(existing.is_relative_to(base) or (base == project_root(ROOT)/'content' and existing == project_root(ROOT)),
            f'Approved storage is missing at {base}.')
    require(existing.is_dir() and os.access(existing,os.R_OK | os.X_OK), f'Cannot read {path}.')
    return existing


def _inspect(path, mounts, writable=False):
    existing = _existing(path)
    target = next(p for p in (existing, *existing.parents) if p in mounts)
    mount = mounts[target]
    if any(path.is_relative_to(root) for root in (Path('/mnt'), Path('/media'), Path('/run/media'))):
        require(target != Path('/') and target not in BROAD, f'Mount the media disk for {path} first.')
    dev = existing.stat().st_dev
    require(f'{os.major(dev)}:{os.minor(dev)}' == mount['dev'],
            f'Mount changed at {path}. Recreate the worker after mounting the disk.')
    if writable or path != existing:
        require(not mount['readonly'] and os.access(existing, os.W_OK), f'Cannot write to {path}.')
        require(shutil.disk_usage(existing).free, f'Disk full at {path}.')
    return existing, target, mount


def mount_ids(env, previous=None):
    """Record only consumed media. Compare by host path across changes to the app list."""
    plan = _Plan(env, env['MEDIABOX_SERVICES'].split())
    mounts = _mounts()
    saved, pools = {}, set()
    pending = dict(plan.paths)
    while pending:
        path, writable = pending.popitem()
        existing, target, mount = _inspect(path, mounts, writable)
        identity = [str(path), str(target), mount['fs'], mount['source'], mount['root']]
        before = (previous or {}).get(str(path))
        if before is not None:
            require(identity == before and path == existing, f'Storage changed or missing at {path}.')
        saved[str(path)] = identity
        if mount['pool'] and target not in pools:
            pools.add(target)
            approved = {_path(v) for v in plan.options.get('members',{}).get(str(target), [])}
            require(approved, f'Approve the member disks for pool {target}.')
            actual = _branches(target) if any(target.is_relative_to(r) for r in _roots()) else set()
            require(not actual or actual == approved, f'Pool membership changed at {target}.')
            for member in approved:
                require(member in mounts and not mounts[member]['pool'],
                        f'Missing or invalid pool member mount {member}.')
                _approved(member)
                if member not in saved:
                    pending.setdefault(member, False)
    if plan.probes:
        dl = Path(env['DLDIR'])
        require(all(saved[str(path)][1] == saved[str(dl.parent)][1]
                    for path in plan.probes | {dl/'completed'}),
                'Optimized imports require one filesystem. Use separate folders on different drives.')
    return saved


@contextmanager
def _directory(path, create=False):
    """Walk directory handles without following links, even if a link is swapped in."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open('/', flags)
    try:
        for part in path.parts[1:]:
            try:
                child = os.open(part, flags, dir_fd=fd)
            except FileNotFoundError:
                if not create:
                    raise
                os.mkdir(part, mode=0o775, dir_fd=fd)
                child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def prepare(model, env):
    plan = _Plan(env, model)
    mount_ids(dict(env, MEDIABOX_SERVICES=' '.join(model)))
    if SYNC_PAIR <= set(model):
        # Docker would otherwise leave a root-owned mountpoint inside /srv,
        # making an unprivileged snapshot impossible. Never cover existing files.
        target = project_root(ROOT)/'filebrowser-quantum/shared/Shared'
        with _directory(target, create=True) as fd:
            require(not os.listdir(fd), 'Move files out of FileBrowser’s Shared folder before pairing Syncthing.')
    for path in plan.paths:
        if not path.exists():
            with _directory(path, create=True):
                pass
    for path in plan.probes:
        try:
            with tempfile.NamedTemporaryFile(dir=Path(env['DLDIR'])/'completed') as source, \
                    tempfile.TemporaryDirectory(dir=path) as dest:
                os.link(source.name, Path(dest)/'test')
        except OSError as exc:
            raise ValueError(f'Hardlinks unavailable at {path}. Turn off optimized imports.') from exc


def browse(path=''):
    roots = _roots()
    if not path:
        return dict(path='',parent='',folders=[str(p) for p in roots])
    folder = _path(path)
    base = _approved(folder, browsing=True)
    existing = _existing(folder)
    children = []
    if existing == folder:
        with _directory(folder) as fd, os.scandir(fd) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    child = str(folder/entry.name)
                    try:
                        _approved(_path(child), browsing=True)
                    except ValueError:
                        continue
                    children.append(child)
    else:
        require(folder == project_root(ROOT)/'content', f'Missing directory {folder}.')
    return dict(path=str(folder), parent='' if folder == base else str(folder.parent),
                folders=sorted(children, key=str.casefold))


def drives():
    mounts = _mounts()
    roots = _roots()
    paths = set(roots) | {p for p in mounts if any(p.is_relative_to(r) for r in roots)}
    result = []
    for path in sorted(paths):
        try:
            existing, target, mount = _inspect(_path(str(path)), mounts)
            usage = shutil.disk_usage(existing)
            result.append(dict(path=str(path), free=usage.free, total=usage.total, fs=mount['fs'],
                               readonly=mount['readonly'] or not os.access(existing,os.W_OK),
                               pool=mount['pool'], mount=str(target),
                               members=sorted(map(str,_branches(target))) if mount['pool'] and target in paths else []))
        except (OSError, ValueError):
            continue
    return result
