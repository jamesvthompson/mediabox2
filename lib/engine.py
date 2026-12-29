"""Native Compose, scoped to one local installation. Never print a rendered config."""
import errno
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from settings import ROOT, PATHS, atomic, encode, require, mount_ids, validate
import recovery
from integrations import dashboards

DEBUG = False


def run(args, env=None, capture=False):
    if DEBUG:
        print('+', ' '.join(map(str,args)), file=sys.stderr)
    p = subprocess.run(args, cwd=ROOT, env=env, text=True,
                       stdout=subprocess.PIPE if capture else None)
    if p.returncode:
        raise RuntimeError(f'{args[0]} failed (exit {p.returncode}). Check errors above.')
    return p.stdout or ''


def local_docker():
    run(['docker','compose','version'], capture=True)
    endpoint = os.environ.get('DOCKER_HOST') or run(
        ['docker','context','inspect','--format','{{.Endpoints.docker.Host}}'],capture=True).strip()
    require(endpoint.startswith('unix://') and not (os.getenv('DOCKER_CONTEXT') and os.getenv('DOCKER_HOST')),
            'Use one local Docker context for host bind mounts.')
    run(['docker','info','--format','{{.ServerVersion}}'],capture=True)


def check_project(env, new=False):
    project = env['COMPOSE_PROJECT_NAME']
    ids = run(['docker','ps','-aq','--filter',f'label=com.docker.compose.project={project}'],capture=True).split()
    require(not (ids and new), f'Project {project} is in use. Choose another project name.')
    if ids:
        dirs = run(['docker','inspect','--format',
                    '{{index .Config.Labels "com.docker.compose.project.working_dir"}}',*ids],capture=True)
        require(all(Path(x).resolve() == ROOT for x in dirs.splitlines()),
                'A different working directory owns this Docker project. Nothing changed.')


class Stack:
    def __init__(self, env, apps, lock=None):
        self.env = env
        self.ids = validate(env, apps)
        self.lock = lock
        self.files = [ROOT/'compose.base.yml']
        for name in self.ids:
            if name == 'plex' and env['PLEX_GPU'] != 'none':
                name = 'plex-' + env['PLEX_GPU'] + '-gpu'
            self.files.append(ROOT/'modules'/f'{name}.yml')
        for path in self.files:
            require(path.is_file() and not path.is_symlink(), f'Missing or invalid module {path.name}')
        if lock:
            require(lock.is_file() and not lock.is_symlink(), 'Missing image lock. Restore a verified backup.')
            data = json.loads(lock.read_text())
            require(set(data) == {'services'} and set(data['services']) == set(self.ids),
                    'Image lock does not match selection.')
            for item in data['services'].values():
                require(set(item) == {'image'} and re.fullmatch(r'[\w./:@-]+@sha256:[0-9a-f]{64}',item['image']),
                        'Invalid image lock.')
            self.files.append(lock)

    def call(self,*args,capture=False):
        cmd = ['docker','compose','--project-directory',str(ROOT),'-p',self.env['COMPOSE_PROJECT_NAME'],
               '--env-file','/dev/null']
        for f in self.files:
            cmd.extend(['-f',str(f)])
        child = {k:v for k,v in os.environ.items() if not k.startswith('COMPOSE_')}
        child.update(self.env)
        return run(cmd+list(args), child, capture)

    def model(self):
        data = json.loads(self.call('config','--format','json',capture=True))['services']
        require(set(data) == set(self.ids), 'Rendered service set differs from the plan.')
        seen = set()
        for name,c in data.items():
            for p in c.get('ports',[]):
                key = (p.get('host_ip'),str(p['published']),p.get('protocol','tcp'))
                require(key not in seen, f'Duplicate published port {key} in {name}')
                seen.add(key)
        return data

    def up(self):
        self.call('up','-d','--wait','--wait-timeout','180')
        actual = set(self.call('ps','--status','running','--services',capture=True).split())
        require(set(self.ids) <= actual, 'Missing running services. Check mediabox status and logs.')

    def lock_images(self, model, output, previous=None):
        # Preserve the deployed digests for unchanged services unless Update was requested.
        kept = {}
        if previous:
            old = json.loads(previous.lock.read_text())['services']
            kept = {s:v for s,v in old.items() if s in self.ids and
                    not (s == 'plex' and previous.env['PMSTAG'] != self.env['PMSTAG'])}
        new = [s for s in self.ids if s not in kept]
        if new:
            for attempt in range(3):
                try:
                    self.call('pull', *new)
                    break
                except RuntimeError:
                    if attempt == 2:
                        raise
                    print('Image pull interrupted. Retrying before any services are stopped.',file=sys.stderr)
                    time.sleep(2**(attempt+1))
        for name in new:
            image = model[name]['image']
            refs = json.loads(run(['docker','image','inspect','--format','{{json .RepoDigests}}',image],
                                  capture=True))
            require(refs, f'No digest for {name}')
            kept[name] = {'image':refs[0]}
        atomic(output, json.dumps({'services':kept}, indent=2)+'\n')


def check_hardware(env, ids, setup=False):
    if 'plex' in ids:
        if env['PLEX_GPU']=='intel':
            require(Path('/dev/dri').is_dir(), 'Intel GPU missing. Choose software transcoding.')
        elif env['PLEX_GPU']=='nvidia':
            require('nvidia' in json.loads(run(['docker','info','--format','{{json .Runtimes}}'],capture=True)),
                    'Install NVIDIA Container Toolkit or choose software transcoding.')
    for name in set(ids) & {'qbittorrentvpn','delugevpn'}:
        require(Path('/dev/net/tun').exists(), 'VPN needs /dev/net/tun.')
        folder = ROOT/name/('config/openvpn' if name=='delugevpn' else 'openvpn')
        require(folder.resolve()==folder, 'VPN settings folder must not be linked.')
        options = ['--setup'] if setup and not any(folder.glob('*.ovpn')) else []
        run([sys.executable,str(ROOT/'ovpn/check.py'),str(folder),*options])


def check_ports(model, previous=None):
    """Catch collisions before pulling images or pausing the installed project."""
    def bindings(services):
        for name, svc in services.items():
            for port in svc.get('ports', []):
                yield name, (port['host_ip'], int(port['published']), port.get('protocol','tcp'))

    existing = {key for _,key in bindings(previous or {})}
    for name,key in bindings(model):
        if key in existing:
            continue
        ip, port, protocol = key
        kind = socket.SOCK_DGRAM if protocol == 'udp' else socket.SOCK_STREAM
        try:
            with socket.socket(socket.AF_INET,kind) as sock:
                sock.bind((ip,port))
        except OSError as exc:
            if exc.errno == errno.EADDRINUSE:
                raise ValueError(f'{name} needs {ip}:{port}/{protocol}. This port is already in use. '
                                 'Check docker ps and other local services before retrying.') from None
            # Docker can publish privileged host ports on behalf of a regular user.
            if exc.errno != errno.EACCES:
                raise


def prepare_paths(model, env):
    media = [Path(env[k]) for k in PATHS]
    for p in media + [media[0]/'completed',media[0]/'incomplete']:
        if not p.exists():
            p.mkdir(parents=True,exist_ok=True)
    if 'couchpotato' in model:
        # This older image otherwise creates two empty hooks owned by root.
        for subdir in ('custom-cont-init.d', 'custom-services.d'):
            path = ROOT/'couchpotato'/subdir
            require(path.resolve()==path, 'Check linked CouchPotato config directories.')
            path.mkdir(parents=True,exist_ok=True)
    if 'plex' in model:
        # Plex creates the parent directories as root if they are absent.
        logs = ROOT/'plex/Library/Application Support/Plex Media Server/Logs'
        require(logs.resolve()==logs, 'Check linked Plex config directories.')
        logs.mkdir(parents=True,exist_ok=True)
    for name,svc in model.items():
        for vol in svc.get('volumes',[]):
            if vol.get('type') != 'bind':
                continue
            path = Path(vol['source'])
            if path.is_relative_to(ROOT):
                require(path.resolve()==path and path != ROOT, f'Unsafe bind for {name}')
                path.mkdir(parents=True,exist_ok=True)
            elif any(path.is_relative_to(m) for m in media):
                if not path.exists():
                    path.mkdir(parents=True)
            else:
                require(path.exists(), f'Missing bind for {name}: {path}')
                continue
            require(os.access(path,os.R_OK | os.X_OK | (0 if vol.get('read_only') else os.W_OK)),
                    f'Check permissions for {name}: {path}')


def snapshot(stack, restart=True):
    running = stack.call('ps','--status','running','--services',capture=True).split()
    try:
        if running:
            stack.call('stop',*running)
        path = recovery.backup(ROOT, stack.ids)
        print('Verified backup:',path)
    except BaseException:
        if running:
            stack.call('start',*running)
        raise
    if running and restart:
        stack.call('start',*running)
    return path


def verify_mounts(stack):
    saved = json.loads((ROOT/'.mounts.json').read_text())
    require(mount_ids(stack.env,saved)==saved, 'Paths changed. Review settings before starting.')


def deploy(env, apps, old=None, update=False, origin=None):
    candidate = Stack(env,apps)
    model = candidate.model()
    check_project(env,new=old is None)
    check_ports(model,old.model() if old else None)
    recorded = json.loads((ROOT/'.mounts.json').read_text()) if old else None
    mounts = mount_ids(env,recorded)
    if not origin:
        check_hardware(env,candidate.ids,setup=True)
    if not old and not origin:
        existing = [name for name in candidate.ids if (ROOT/name).is_dir() and any((ROOT/name).iterdir())]
        if existing:
            print('Existing app data will be reused:',', '.join(existing))
    with tempfile.TemporaryDirectory(dir=ROOT, prefix='.candidate-') as tmp:
        lock = Path(tmp)/'images.json'
        candidate.lock_images(model,lock,None if update else old)
        stack = Stack(env,apps,lock)
        stack.model()
        if origin:
            copied = recovery.import_legacy(ROOT,origin,stack.ids)
            print('Copied:',', '.join(copied))
            check_hardware(env,stack.ids,setup=True)
        prepare_paths(model,env)
        require(mounts == mount_ids(env), 'Mount changed during preparation.')
        backup = snapshot(old,restart=False) if old else None
        try:
            dashboards(ROOT,stack.ids,env)
            stack.up()
            removed = sorted(set(old.ids)-set(stack.ids)) if old else []
            if removed:
                old.call('rm','-s','-f',*removed)
            atomic(ROOT/'.mounts.json',json.dumps(mounts)+'\n')
            atomic(ROOT/'.images.json',lock.read_text())
            atomic(ROOT/'.env',encode(env))
        except BaseException:
            print('Deployment failed. Attempting recovery.',file=sys.stderr)
            try:
                stack.call('down')
                if backup:
                    recovery.restore(ROOT,backup)
                    dashboards(ROOT,old.ids,old.env)
                    old.up()
                    print('Previous stack restored.', file=sys.stderr)
            except BaseException as err:
                print('Recovery needs attention:',err,'Backup:',backup,file=sys.stderr)
            raise
    print('Running:',', '.join(stack.ids))
    print('Use connect to review application setup. A running container may still need first sign-in.')

