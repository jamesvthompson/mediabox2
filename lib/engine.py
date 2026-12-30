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
from settings import ROOT, project_root, SOURCE, atomic, encode, require, mount_ids, validate
import advanced
import network_tools
import hardware
import recovery

DEBUG = False


class RegistryBusy(RuntimeError):
    """A registry asked the local Docker daemon to slow down."""


def run(args, env=None, capture=False):
    if DEBUG:
        print('+', ' '.join(map(str,args)), file=sys.stderr)
    managed = os.getenv('MB_WORKER')=='1'
    p = subprocess.run(args, cwd=project_root(ROOT), env=env, text=True,
                       stderr=subprocess.PIPE if managed else None,
                       stdout=subprocess.PIPE if capture else None)
    if p.returncode:
        if managed:
            stage = next((s for s in ('pull','up','config','inspect','ps','create','logs','down',
                          'stop','rm','restart','start','port','version') if s in args),'check')
            detail = (p.stderr or '').strip().splitlines()
            # Only identify the step in HTTP errors. Keep diagnostics in operator logs.
            if detail and stage!='config':
                print('Docker',stage,detail[-1][:600],file=sys.__stderr__,flush=True)
            if stage=='pull':
                if re.search(r'toomanyrequests|too many requests|rate limit|\b429\b', p.stderr or '', re.I):
                    raise RegistryBusy('The image registry is limiting downloads. Wait a few minutes and retry.')
                raise RuntimeError('Unable to download the selected images. Check registry access and retry.')
            raise RuntimeError(f'{Path(args[0]).name} {stage} failed. Check the worker log and application status.')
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
        require(all(Path(x).resolve() == project_root(ROOT) for x in dirs.splitlines()),
                'A different working directory owns this Docker project. Nothing changed.')


def image_lock(image, refs):
    """Match a pulled image to its own repository even when Docker lists several aliases."""
    def repository(value):
        name = re.sub(r':[^/]+$', '', value.split('@')[0]).removeprefix('docker.io/')
        return name.removeprefix('library/')
    matches = {ref for ref in refs or () if repository(ref)==repository(image)
               and re.fullmatch(r'[\w./:-]+@sha256:[a-f0-9]{64}',ref)}
    require(len(matches)==1, 'Cannot identify a unique digest for '+image+'. Check the local image and retry.')
    return matches.pop()


class Stack:
    def __init__(self, env, apps, lock=None):
        self.env = env
        self.ids = validate(env, apps)
        self.helpers = {s for s in self.ids if apps[s].get("internal")}
        self.lock = lock
        source = SOURCE
        self.files = [source/'compose.base.yml']
        self.gpu = hardware.variables(env, self.ids)
        for name in self.ids:
            for file in hardware.fragments(env, name):
                self.files.append(source/'modules'/f'{file}.yml')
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
        cmd = ['docker','compose','--project-directory',str(project_root(ROOT)),'-p',self.env['COMPOSE_PROJECT_NAME'],
               '--env-file','/dev/null']
        for f in self.files:
            cmd.extend(['-f',str(f)])
        child = {k:v for k,v in os.environ.items() if not k.startswith('COMPOSE_')}
        for key in network_tools.SENSITIVE:
            child.pop(key,None)
        child.update({k:v for k,v in self.env.items() if k not in network_tools.SENSITIVE})
        child.update(self.gpu)
        if 'MB_STORAGE' in self.env:
            import volumes
            overlay = volumes.override(self.env, self.ids)
            if overlay:
                with tempfile.NamedTemporaryFile('w', suffix='.yaml') as f:
                    f.write(overlay)
                    f.flush()
                    return run(cmd+['-f', f.name]+list(args), child, capture)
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

    def wait_started(self, services, *, after_backup=False):
        # Compose start and restart may return while the player is still booting.
        # Only wait for services that were requested. Respect intentionally stopped apps.
        remaining=set(services)
        observed, retried = set(), set()
        deadline=time.monotonic()+180
        while remaining:
            output=self.call('ps','--all','--format','json',*sorted(services),capture=True).strip()
            rows=json.loads(output) if output.startswith('[') else [
                json.loads(line) for line in output.splitlines() if line.strip()]
            remaining=set(services)-{row['Service'] for row in rows if row.get('State')=='running'
                                     and row.get('Health') in ('healthy','',None)}
            if remaining and after_backup:
                # A rapid stop/start can leave a service cleanly exited even when
                # Compose reported success. Confirm twice before one bounded retry.
                clean = {row['Service'] for row in rows if row.get('Service') in remaining
                         and row.get('State')=='exited' and str(row.get('ExitCode'))=='0'}
                retry = (clean & observed) - retried
                if retry:
                    verify_mounts(self)
                    print('Retrying a clean exit after backup:',', '.join(sorted(retry)))
                    self.call('up','-d','--no-deps','--no-recreate',*sorted(retry))
                    retried.update(retry)
                observed = clean
            if remaining:
                require(time.monotonic()<deadline,
                        'Still waiting for '+', '.join(sorted(remaining))+'. Check status and logs.')
                time.sleep(2)

    def lock_images(self, model, output, previous=None, refresh=()):
        # Preserve the deployed digests for unchanged services unless Update was requested.
        kept = {}
        if previous:
            old = json.loads(previous.lock.read_text())['services']
            kept = {s:v for s,v in old.items() if s in self.ids and s not in refresh and
                    not (s == 'plex' and previous.env['PMSTAG'] != self.env['PMSTAG'])}
        new = [s for s in self.ids if s not in kept]
        if new:
            for attempt in range(3):
                try:
                    self.call('pull', *new)
                    break
                except RuntimeError as exc:
                    if attempt == 2:
                        raise
                    print('Image pull interrupted. Retrying before any services are stopped.',file=sys.stderr)
                    # Let a per-minute rate window clear, keeping the current stack online.
                    time.sleep((65,130)[attempt] if isinstance(exc,RegistryBusy) else 2**(attempt+1))
        for name in new:
            image = model[name]['image']
            refs = json.loads(run(['docker','image','inspect','--format','{{json .RepoDigests}}',image],
                                  capture=True))
            kept[name] = {'image':image_lock(image,refs)}
        atomic(output, json.dumps({'services':kept}, indent=2)+'\n')


def check_hardware(env, ids, setup=False, profile_root=None):
    profile_root = profile_root or project_root(ROOT)
    advanced.check_devices(env)
    if 'gluetun' in ids:
        require(Path('/dev/net/tun').exists(), 'Gluetun requires the host VPN tunnel device.')
    hardware.preflight(env, ids, lambda: json.loads(
        run(['docker','info','--format','{{json .Runtimes}}'], capture=True)))
    for name in set(ids) & {'qbittorrentvpn','delugevpn'}:
        require(Path('/dev/net/tun').exists(), 'VPN needs /dev/net/tun.')
        folder = profile_root/name/('config/openvpn' if name=='delugevpn' else 'openvpn')
        require(folder.resolve()==folder, 'VPN settings folder must not be linked.')
        options = ['--setup'] if setup and not any(folder.glob('*.ovpn')) else []
        if options:
            region = env.get('MB_REGION', '')
            require(isinstance(region,str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_. -]{0,126}', region),
                    'Choose a PIA region to set up a new VPN profile.')
            options.extend(['--region',region])
        run([sys.executable,str(SOURCE/'ovpn/check.py'),str(folder),*options])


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
    import volumes
    volumes.prepare(model, env)
    # Docker and some entrypoints otherwise create root-owned directories inside
    # the private bind mounts, preventing verified backups by the installer.
    parents = {
        'couchpotato': ('custom-cont-init.d', 'custom-services.d'),
        'plex': ('Library/Application Support/Plex Media Server/Logs',),
        'sqlitebrowser': ('.XDG',),
        'tdarr': ('server/perm',),
    }
    for name in model.keys() & parents.keys():
        for folder in parents[name]:
            path = project_root(ROOT)/name/folder
            require(path.resolve()==path, f'Check linked {name} config directories.')
            path.mkdir(parents=True,exist_ok=True)
    for name,svc in model.items():
        for vol in svc.get('volumes',[]):
            if vol.get('type') != 'bind':
                continue
            path = Path(vol['source'])
            if name=='scrutiny-collector' and str(path)=='/run/udev' and vol.get('read_only'):
                continue  # Validated by Docker on the host, with create_host_path disabled.
            if path.is_relative_to(project_root(ROOT)):
                require(path.resolve()==path and path != project_root(ROOT), f'Unsafe bind for {name}')
                path.mkdir(parents=True,exist_ok=True)
            else:
                require(path.exists(), f'Missing bind for {name}: {path}')
                continue
            require(os.access(path,os.R_OK | os.X_OK | (0 if vol.get('read_only') else os.W_OK)),
                    f'Check permissions for {name}: {path}')


def resume_snapshot(stack, running):
    if set(running) & stack.helpers:
        stack.call('up','-d','--wait','--wait-timeout','180',*running)
    else:
        stack.call('start',*running)


def snapshot(stack, restart=True, automatic=False):
    running = stack.call('ps','--status','running','--services',capture=True).split()
    try:
        if running:
            stack.call('stop',*running)
        path = recovery.backup(project_root(ROOT), stack.ids, automatic=automatic)
        print('Verified backup:',path)
    except BaseException:
        if running:
            if 'MB_STORAGE' in stack.env:
                verify_mounts(stack)
            resume_snapshot(stack,running)
        raise
    if running and restart:
        if 'MB_STORAGE' in stack.env:
            verify_mounts(stack)
        resume_snapshot(stack,running)
        stack.wait_started(running,after_backup='MB_STORAGE' in stack.env)
    return path


def verify_mounts(stack):
    saved = json.loads((project_root(ROOT)/'.mounts.json').read_text())
    require(mount_ids(stack.env,saved)==saved, 'Paths changed. Review settings before starting.')


def independent_additions(old, candidate, apps, model, refresh=()):
    """Only skip the pause when old app configuration and dependencies are unchanged."""
    if (not old or 'MB_STORAGE' not in candidate.env or refresh or network_tools.SENSITIVE.intersection(candidate.env)
            or not set(old.ids) < set(candidate.ids)):
        return []
    added = [s for s in candidate.ids if s not in old.ids]
    if any(apps[s].get('depends','') not in ('','(none)') for s in added):
        return []
    before = Stack(old.env,apps).model()
    return added if all(model[s]==before[s] for s in old.ids) else []


def deploy(env, apps, old=None, update=False, origin=None, planned=None, refresh=(), *, legacy_revision=None):
    candidate = Stack(env,apps)
    model = candidate.model()
    advanced.compatibility(model,apps,project_root(ROOT))
    check_project(env,new=old is None)
    check_ports(model,old.model() if old else None)
    recorded = json.loads((project_root(ROOT)/'.mounts.json').read_text()) if old else None
    mounts = mount_ids(env,recorded)
    require(planned is None or mounts==planned, 'Storage changed since the preview. Check the drives and retry.')
    independent = independent_additions(old,candidate,apps,model,refresh) if not update else []
    if old and not independent:
        recovery.check_space(project_root(ROOT),old.ids)
    if not origin:
        check_hardware(env,candidate.ids,setup=True)
    if not old and not origin:
        existing = [name for name in candidate.ids if (project_root(ROOT)/name).is_dir() and any((project_root(ROOT)/name).iterdir())]
        if existing:
            print('Existing app data will be reused:',', '.join(existing))
    with tempfile.TemporaryDirectory(dir=project_root(ROOT), prefix='.candidate-') as tmp:
        lock = Path(tmp)/'images.json'
        candidate.lock_images(model,lock,None if update else old,refresh)
        if old and refresh and env == old.env and json.loads(lock.read_text()) == json.loads(old.lock.read_text()):
            print('Selected images already match their saved digests. Nothing restarted.')
            return
        stack = Stack(env,apps,lock)
        stack.model()
        require(mounts == mount_ids(env), 'Storage changed while pulling images. Check the drives and retry.')
        if origin:
            require(legacy_revision, 'Review the legacy project before importing.')
            def check_storage():
                require(mounts == mount_ids(env), 'Storage changed during import. Check the drives and retry.')
            copied = recovery.import_legacy(project_root(ROOT), origin, stack.ids,
                                            expected_revision=legacy_revision, before_install=check_storage)
            print('Copied:',', '.join(copied))
            check_hardware(env,stack.ids,setup=True)
            check_storage()
        prepare_paths(model,env)
        require(mounts == mount_ids(env), 'Mount changed during preparation.')
        if independent:
            previous = {key:(project_root(ROOT)/key).read_text() for key in recovery.CONTROLS}
            verify_mounts(old)
        backup = snapshot(old,restart=False,automatic=True) if old and not independent else None
        try:
            require(mounts == mount_ids(env,mounts), 'Storage changed before starting services.')
            advanced.check_devices(env)
            advanced.pending_keys(project_root(ROOT),env,apps,old.env if old else {})
            with network_tools.enrollment(env,project_root(ROOT)):
                if independent:
                    stack.call('up','-d','--wait','--wait-timeout','180','--no-deps',*independent)
                else:
                    stack.up()
            removed = sorted(set(old.ids)-set(stack.ids)) if old else []
            if removed:
                old.call('rm','-s','-f',*removed)
            atomic(project_root(ROOT)/'.mounts.json',json.dumps(mounts)+'\n')
            atomic(project_root(ROOT)/'.images.json',lock.read_text())
            atomic(project_root(ROOT)/'.env',encode(env))
            advanced.pending_keys(project_root(ROOT),env,apps,old.env if old else {},done=True)
        except BaseException:
            print('Deployment failed. Attempting recovery.',file=sys.stderr)
            try:
                if independent:
                    for key,content in previous.items():
                        atomic(project_root(ROOT)/key,content)
                    stack.call('rm','-s','-f',*independent)
                else:
                    stack.call('down')
                if backup:
                    recovery.restore(project_root(ROOT),backup)
                    verify_mounts(old)
                    old.up()
                    print('Previous stack restored.', file=sys.stderr)
            except BaseException as err:
                print('Recovery needs attention:',err,'Backup:',backup,file=sys.stderr)
            raise
    if backup:
        recovery.maintain(project_root(ROOT),backup)
    print('Started:',', '.join(independent or stack.ids))
    print('Use connect to review application setup. A running container may still need first sign-in.')

