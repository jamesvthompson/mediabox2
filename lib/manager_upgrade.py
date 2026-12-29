"""Local, health-gated manager replacement. Only a host operator can stage images."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from settings import PROJECT, ROOT, atomic, read_env, require
import volumes

STATE = Path('/state')
PROJECT_NAME = 'mediabox-management'
HELPER = '/opt/mediabox/lib/manager_upgrade.py'
SWITCH = {'manager-update': 'prepared', 'manager-rollback': 'previous'}
CONFIG = ('compose.yaml', 'installation.json', 'fingerprint.txt', 'web/key.pem', 'web/cert.pem',
          'worker/manager.json', '.manager-tool')


def read(path, default=None):
    require(not path.is_symlink(), 'Check for links in management files.')
    return json.loads(path.read_text()) if path.exists() else default


def save(path, value):
    atomic(path, json.dumps(value, indent=2) + '\n')


@contextmanager
def lock(folder, flags):
    path = folder / 'manager.lock'
    with os.fdopen(os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600), 'r+') as f:
        try:
            fcntl.flock(f, flags)
        except BlockingIOError:
            raise RuntimeError('Wait for the running task before changing Mediabox.') from None
        yield


@contextmanager
def activity(op):
    """Keep stack jobs and host-initiated manager replacements mutually exclusive."""
    if op in SWITCH or op == 'retire-storage' or not STATE.is_dir():
        yield
    else:
        # Resume runs during worker startup. Let the helper finish its health checks first.
        flags = fcntl.LOCK_SH | (0 if op == 'resume' else fcntl.LOCK_NB)
        with lock(STATE, flags):
            yield


def busy():
    if not STATE.is_dir():
        return False
    try:
        with lock(STATE, fcntl.LOCK_SH | fcntl.LOCK_NB):
            return False
    except RuntimeError:
        return True


def overlaps(path, root):
    return path.is_relative_to(root) or root.is_relative_to(path)


def coverage(path, legacy, projects):
    for directory in [legacy, *projects]:
        if directory and Path(path).is_relative_to(directory):
            return f'Read-only access remains through {directory}.'
    return ''


def storage(data, roots, removing=()):
    """Check every saved stack, including stopped apps, extra libraries and pool members."""
    legacy = os.getenv('MB_LEGACY', '')
    projects = json.loads(os.getenv('MB_PROJECTS', '[]'))
    rows = []
    for path in roots:
        parent = next((r for r in roots if r != path and r not in removing and Path(path).is_relative_to(r)), '')
        issue = f'Another approval still grants access through {parent}. Remove that approval first.' if parent else ''
        rows.append(dict(path=path, apps=set(), stacks=set(), issue=issue, warning=coverage(path, legacy, projects)))
    if not rows:
        return []
    try:
        projects = data/'projects'
        require(not projects.is_symlink(), 'Linked projects directory.')
        folders = [data] + (sorted(projects.iterdir()) if projects.is_dir() else [])
        for folder in folders:
            require(not folder.is_symlink(), 'Linked stack directory.')
            envfile = folder/'.env'
            manifest = folder/'.mounts.json'
            if not (envfile.exists() or manifest.exists() or envfile.is_symlink() or manifest.is_symlink()):
                continue
            env = read_env(envfile)
            saved = read(manifest)
            require(isinstance(saved, dict) and all(Path(p).is_absolute() for p in saved),
                    'Invalid storage inventory.')
            stack = 'my-stack' if folder == data else folder.name
            require(env['COMPOSE_PROJECT_NAME'] == stack, 'Wrong project name.')
            token = PROJECT.set(folder)
            try:
                paths = {app: volumes._Plan(env, [app]).paths for app in env['MEDIABOX_SERVICES'].split()}
            finally:
                PROJECT.reset(token)
            for row in rows:
                root = Path(row['path'])
                apps = {app for app, used in paths.items() if any(overlaps(p, root) for p in used)}
                if apps or any(overlaps(Path(p), root) for p in saved):
                    row['stacks'].add(stack)
                    # Pool members can be tracked in the inventory without a direct app bind.
                    row['apps'].update(apps or paths.keys())
    except (ValueError, TypeError, KeyError, AttributeError, OSError):
        for row in rows:
            row['issue'] = 'Check saved stack settings and mount inventories before removing storage.'
    return [dict(row, apps=sorted(row['apps']), stacks=sorted(row['stacks'])) for row in rows]


def describe():
    info = read(STATE/'manager.json', {})
    return dict(current=os.getenv('MB_VERSION', 'development'), release=os.getenv('MB_RELEASE', 'development'),
                previous=info.get('previous', {}).get('version', ''),
                prepared=info.get('prepared', {}).get('version', ''), status=info.get('status', ''),
                busy=busy(), storage=storage(ROOT, json.loads(os.getenv('MB_ROOTS', '[]'))))


def docker(*args):
    result = subprocess.run(['docker', *args], stdout=subprocess.PIPE, text=True)
    require(result.returncode == 0, 'Docker could not complete the manager operation.')
    return result.stdout.strip()


def check_retirement(data, roots, remove):
    require(remove and set(remove) <= set(roots), 'Choose an approved storage directory.')
    for row in storage(data, roots, removing=remove):
        if row['path'] in remove:
            require(not row['issue'], row['issue'])
            require(not row['stacks'], 'Move storage first in ' + ', '.join(row['stacks']) + '.')
    # Also check actual mounts, including stopped containers and other Compose projects.
    check_binds(remove, stopped=True)


def check_binds(paths, stopped):
    ids = docker('ps', '-aq' if stopped else '-q').split()
    if ids:
        fmt = '{{json (index .Config.Labels "com.docker.compose.project")}}\t{{json .Mounts}}'
        for line in docker('inspect', '--type', 'container', '--format', fmt, *ids).splitlines():
            project, mounts = map(json.loads, line.split('\t'))
            if project != PROJECT_NAME:
                for mount in mounts or ():
                    if mount['Type'] == 'bind':
                        require(not any(overlaps(Path(mount['Source']), Path(r)) for r in paths),
                                'A Docker container still uses this directory. ' +
                                ('Move its bind mount first.' if stopped else 'Stop it before copying.'))


def copy_storage(roots, source, target, image):
    old, new = volumes._path(source), volumes._path(target)
    approved = list(map(Path, roots))
    require(any(old.is_relative_to(r) for r in approved) and any(new.is_relative_to(r) for r in approved)
            and not any(old.is_relative_to(r) and new.is_relative_to(r) for r in approved)
            and not overlaps(old, new) and not any(',' in p for p in (source, target)),
            'Choose folders on two separate approved roots.')
    check_binds([source, target], stopped=False)
    print(docker('run', '--rm', '--pull=never', '--network', 'none', '--user', f'{os.getuid()}:{os.getgid()}',
                 '--read-only', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
                 '--mount', 'type=bind,source=/proc/1/mountinfo,target=/host/mountinfo,readonly',
                 '--mount', f'type=bind,source={source},target={source},readonly',
                 '--mount', f'type=bind,source={target},target={target}',
                 image, '/opt/mediabox/lib/copy_storage.py', source, target))


def images(version, release):
    require(isinstance(version, str) and re.fullmatch(r'[0-9a-f]{16}(?:[0-9a-f]{24})?', version),
            'Invalid manager revision.')
    pair = dict(version=version, release=release)
    for name in ('worker', 'web'):
        tag = f'mediabox-{name}:{version[:16]}'
        fmt = '{{.Id}} {{index .Config.Labels "org.opencontainers.image.revision"}}'
        result = docker('image', 'inspect', '--format', fmt, tag).split()
        require(len(result) == 2 and result[1] == version and re.fullmatch('sha256:[0-9a-f]{64}', result[0]),
                'Rebuild the original manager images on the host.')
        pair[name] = result[0]
    return pair


def verified(pair):
    require(pair and pair == images(pair['version'], pair['release']),
            'The saved manager images have changed. Stage the reviewed build again.')
    return pair


def launch(operation, *args):
    """Never accept a repository, image, Compose file or command from a browser."""
    current = images(os.environ['MB_VERSION'], os.getenv('MB_RELEASE', 'development'))
    base = ROOT.parent
    docker('run', '-d', '--rm', '--pull=never', '--name', PROJECT_NAME+'-updater',
           '--network', 'none', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
           '--read-only', '--tmpfs', '/tmp', '--user', f'{os.getuid()}:{os.getgid()}',
           '--group-add', os.environ['MB_GID'], '--mount', f'type=bind,source={base},target={base}',
           '--mount', 'type=bind,source=/var/run/docker.sock,target=/var/run/docker.sock',
           current['worker'], HELPER, str(base), operation, *args)
    print('Manager change requested. The dashboard may reconnect while health checks run.')


def start(operation):
    require(operation in SWITCH, 'Choose a manager update or rollback.')
    pair = read(STATE/'manager.json', {}).get(SWITCH[operation])
    require(pair, 'No saved build is available for this action.')
    verified(pair)
    launch(operation, pair['version'])


def retire(path):
    require(isinstance(path, str), 'Choose an approved storage directory.')
    check_retirement(ROOT, json.loads(os.environ['MB_ROOTS']), [path])
    launch('retire-storage', path)


def compose(base, *args):
    # Bind at the same absolute path so Compose keeps its original project labels.
    docker('compose', '--env-file', '/dev/null', '-p', PROJECT_NAME, '-f', str(base/'compose.yaml'), *args)


def activate(base):
    compose(base, 'up', '-d', '--force-recreate', '--wait', '--wait-timeout', '120')


def checkpoint(base, credentials):
    snapshot = {}
    names = CONFIG + (('web/auth.json', 'web/pairing') if credentials else ())
    for name in names:
        path = base/name
        require(not path.is_symlink(), 'Check linked management files.')
        snapshot[name] = path.read_text() if path.exists() else None
    save(base/'.manager-recovery.json', snapshot)


def recover(base):
    journal = base/'.manager-recovery.json'
    saved = read(journal)
    require(isinstance(saved, dict) and set(CONFIG) <= set(saved) <= set(CONFIG) | {'web/auth.json', 'web/pairing'}
            and all(v is None or isinstance(v, str) for v in saved.values()), 'Check the manager checkpoint.')
    previous = saved['compose.yaml'] is not None
    if not previous and (base/'compose.yaml').exists():
        compose(base, 'down')
    for name, value in saved.items():
        if value is None:
            (base/name).unlink(missing_ok=True)
        else:
            atomic(base/name, value)
    if previous:
        activate(base)
    journal.unlink()
    return previous


def current_pair(config):
    services = config['services']
    env = services['worker']['environment']
    current = images(env['MB_VERSION'], env.get('MB_RELEASE', 'development'))
    for name in ('worker', 'web'):
        require(services[name]['image'] == f"mediabox-{name}:{current['version'][:16]}",
                'Check the installed management images.')
    return current


def install(base, args, candidate):
    # Credentials and mount generation remain isolated from Docker and the network.
    docker('run', '--rm', '--pull=never', '--network', 'none', '--user', f'{os.getuid()}:{os.getgid()}',
           '--cap-drop', 'ALL', '--mount', f'type=bind,source={base},target=/install', candidate['worker'],
           '/opt/mediabox/manager/init.py', *args)


def change(base, op, args):
    store = base/'worker'/'manager.json'
    journal = base/'.manager-recovery.json'
    if journal.exists():
        require(op in ('install', 'manager-rollback', 'recover'), 'Finish recovery on the server before making changes.')
        recover(base)
        if op == 'recover':
            return
        raise ValueError('Recovered an interrupted manager change. Check the manager, then retry.')
    require(op != 'recover', 'Recovery has already finished. Check the manager and retry.')
    info = read(store, {})
    config = read(base/'compose.yaml')
    settings = read(base/'installation.json')
    current = current_pair(config) if config else None
    require(current or op == 'install', 'Install the manager before making changes.')
    if op == 'copy-storage':
        copy_storage(settings['roots'], *args, current['worker'])
        return
    if op == 'prepare':
        candidate = images(*args)
        require(candidate != current, 'This manager build is already installed.')
        save(store, dict(info, prepared=candidate, status='Reviewed build ready to install.'))
        return

    if op == 'install':
        candidate = images(args[args.index('--version')+1], args[args.index('--release')+1])
        remove = [args[i+1] for i, arg in enumerate(args) if arg == '--remove-storage']
    elif op == 'retire-storage':
        candidate, remove = current, args
    else:
        require(op in SWITCH, 'Unknown manager operation.')
        candidate = verified(info.get(SWITCH[op]))
        require(not args or args == [candidate['version']], 'The staged build changed. Review it again.')
        remove = []
    if remove:
        os.environ['MB_ROOTS'] = json.dumps(settings['roots'])
        check_retirement(base/'appdata', settings['roots'], remove)
    checkpoint(base, not current or '--repair-code' in args)
    try:
        if op == 'install':
            install(base, args, candidate)
        else:
            services = config['services']
            worker = services['worker']
            if remove:
                settings['roots'] = [r for r in settings['roots'] if r not in remove]
                worker['volumes'] = [v for v in worker['volumes'] if v['source'] not in remove or v.get('read_only')]
                worker['environment']['MB_ROOTS'] = json.dumps(settings['roots'])
                save(base/'installation.json', settings)
            # A manual rollback preserves current storage approvals, credentials and ports.
            for name in ('worker', 'web'):
                services[name]['image'] = f"mediabox-{name}:{candidate['version'][:16]}"
            worker['environment'].update(MB_VERSION=candidate['version'], MB_RELEASE=candidate['release'])
            save(base/'compose.yaml', config)
        activate(base)
        if current and candidate != current:
            info['previous'] = current
        if info.get('prepared') == candidate:
            del info['prepared']
        info['status'] = 'Storage approval removed. Files kept.' if remove else 'Both manager services are healthy.'
        if remove:
            retained = read(base/'installation.json')
            for path in remove:
                warning = coverage(path, retained.get('legacy', ''), retained.get('projects', []))
                if warning:
                    print(warning)
                    info['status'] += ' ' + warning
        save(store, info)
        # Keep a host-only, offline recovery entry even after switching to an older worker.
        if op in ('install', 'manager-update'):
            atomic(base/'.manager-tool', candidate['worker'] + '\n')
        journal.unlink()
    except Exception as error:
        try:
            previous = recover(base)
        except Exception as recovery_error:
            raise RuntimeError('Manager recovery incomplete. Keep .manager-recovery.json and rerun the installer.') from recovery_error
        msg = 'Manager change failed. Previous manager restored.' if previous else 'Manager installation failed.'
        save(store, dict(read(store, {}), status=msg))
        raise RuntimeError(msg) from error


def main(base, op, args):
    os.umask(0o077)
    require(base.is_absolute() and (base/'.manager-install').is_file(), 'Check the manager directory.')
    require(not any((base/d).is_symlink() for d in ('worker', 'web', 'appdata')), 'Check management directories.')
    (base/'worker').mkdir(exist_ok=True)
    with lock(base/'worker', fcntl.LOCK_EX | fcntl.LOCK_NB):
        change(base, op, args)


if __name__ == '__main__':
    try:
        main(Path(sys.argv[1]), sys.argv[2], sys.argv[3:])
    except (ValueError, RuntimeError, OSError) as exc:
        sys.exit(str(exc))
