"""Build the management project inside a networkless, unprivileged container."""
import argparse
import ipaddress
import json
import os
import re
import secrets
import subprocess
from pathlib import Path

os.umask(0o077)
parser = argparse.ArgumentParser()
for key in ('base','host','version','machine','gid','port'):
    parser.add_argument('--'+key, required=True)
parser.add_argument('--storage', action='append', default=[])
parser.add_argument('--remove-storage', action='append', default=[])
parser.add_argument('--release', default='development')
parser.add_argument('--project', action='append', default=[])
parser.add_argument('--remove-project', action='append', default=[])
parser.add_argument('--device', action='append', default=[])
parser.add_argument('--legacy', default='')
parser.add_argument('--repair-code', action='store_true')
parser.add_argument('--detach-legacy', action='store_true')
parser.add_argument('--check-paths', action='store_true')
args = parser.parse_args()
root = Path('/install')
base = Path(args.base)
host = ipaddress.IPv4Address(args.host)
if not (host.is_private and not host.is_loopback and not host.is_unspecified
        and not host.is_link_local and not host.is_multicast and not host.is_reserved):
    parser.error('Choose a private LAN address.')
if not args.port.isdigit() or not 1024 <= int(args.port) <= 65535:
    parser.error('Choose a management port from 1024 to 65535.')
if not re.fullmatch('[0-9a-f]{16,40}',args.version) or not args.gid.isdigit():
    parser.error('Invalid version or Docker group.')

def write(path, content):
    tmp = root / ('.new-' + secrets.token_hex(8))
    tmp.write_text(content)
    tmp.replace(path)

for name in ('appdata','ipc','web','worker'):
    directory = root/name
    if directory.is_symlink():
        parser.error('Check linked management directories.')
    if not args.check_paths:
        directory.mkdir(mode=0o700,exist_ok=True)
settings = root / 'installation.json'
if settings.is_symlink():
    parser.error('Check the saved installation settings.')
prior = json.loads(settings.read_text()) if settings.is_file() else {}
if prior and prior['base'] != str(base):
    parser.error('Do not move a live manager. Restore from backup.')
if not set(args.remove_storage) <= set(prior.get('roots',[])) or set(args.remove_storage) & set(args.storage):
    parser.error('Remove only an existing storage approval. Do not add it in the same command.')
roots = [p for p in dict.fromkeys(prior.get('roots',[]) + args.storage) if p not in args.remove_storage]
if any(Path(removed).is_relative_to(root) for removed in args.remove_storage for root in roots):
    parser.error('A parent storage approval still grants access. Remove that parent approval first.')
legacy = '' if args.detach_legacy else args.legacy or prior.get('legacy','')
projects = [p for p in dict.fromkeys(prior.get('projects',[]) + args.project)
            if p not in args.remove_project]
for project in projects:
    for other in [*roots,legacy,prior.get('legacy',''),*(p for p in projects if p != project)]:
        if other and (Path(project).is_relative_to(other) or Path(other).is_relative_to(project)):
            parser.error('Keep Compose projects separate from storage, other projects and legacy installs.')
if str(base) in projects:
    parser.error('Keep projects outside the management directory.')
for path in [base,*map(Path,roots+projects),*([Path(legacy)] if legacy else [])]:
    if (path.anchor != '/' or len(path.parts) < 3 or path.is_relative_to('/opt/mediabox') or
        any(part.startswith('.') for part in path.parts) or
        set(str(path)) & set('$:,\\') or not str(path).isprintable() or
        path.parts[1] not in {'mnt','media','home','srv','opt','tmp','data','storage'} or
        path.parts[1]=='home' and len(path.parts)<4):
        parser.error(f'Choose a dedicated local directory for {path}.')
    if path != base and (base.is_relative_to(path) or path.is_relative_to(base)):
        parser.error('Storage and manager folders must be separate.')
if str(base) in roots or str(base)==legacy:
    parser.error('Storage and manager folders must be separate.')
# The original installer put media in <project>/content by default. Only an
# explicit storage approval can make that subtree writable, never app settings.
# Also check the previous project when replacing or detaching its read-only bind.
for project in {legacy, prior.get('legacy','')} - {''}:
    old = Path(project)
    for folder in map(Path, roots):
        if old.is_relative_to(folder) or (folder.is_relative_to(old) and
                                          not folder.is_relative_to(old/'content')):
            parser.error('Inside a legacy project, approve only its content folder or a folder within it.')
if args.check_paths:
    for path in [*roots,legacy,*projects]:
        if path:
            print(path)
    raise SystemExit
web = root/'web'
auth = web/'auth.json'
if any((web/p).is_symlink() for p in ('auth.json','pairing','key.pem','cert.pem')):
    parser.error('Check web credentials.')
if args.repair_code:
    auth.unlink(missing_ok=True)
if not auth.exists() and (args.repair_code or not (web/'pairing').is_file()):
    write(web/'pairing', secrets.token_hex(12)+'\n')
cert = web/'cert.pem'
key = web/'key.pem'
def openssl(*args):
    return subprocess.run(['openssl',*args],capture_output=True,text=True)
if (not cert.exists() or not key.exists() or prior.get('host') != str(host) or
        openssl('x509','-checkend','604800','-noout','-in',cert).returncode):
    openssl('req','-x509','-newkey','rsa:2048','-nodes','-days','365','-subj','/CN=Mediabox',
            '-addext',f'subjectAltName=IP:{host}','-keyout',key,'-out',cert).check_returncode()
fingerprint = openssl('x509','-in',cert,'-noout','-fingerprint','-sha256')
fingerprint.check_returncode()
write(root/'fingerprint.txt',fingerprint.stdout)

def bind(source,target=None,readonly=False):
    return dict(type='bind',source=str(source),target=str(target or source),
                read_only=readonly,bind=dict(create_host_path=False))

def service(name, health):
    return dict(image=f'mediabox-{name}:{args.version[:16]}',pull_policy='never',
                user=f'{os.getuid()}:{os.getgid()}', restart='unless-stopped',
                read_only=True, tmpfs=['/tmp:rw,nosuid,nodev,size=64m,mode=1777'],
                cap_drop=['ALL'], security_opt=['no-new-privileges:true'],
                logging=dict(driver='local',options={'max-size':'5m','max-file':'2'}),
                environment=dict(MB_HOST=str(host),MB_PORT=str(int(args.port))),
                volumes=[bind(base/name,'/state'),bind(base/'ipc','/run/mediabox')],
                healthcheck=dict(test=['CMD','python3','-c',health],
                                 interval='30s',start_interval='2s',timeout='6s',retries=3,start_period='15s'))
websvc = service('web',"import ssl,urllib.request; urllib.request.urlopen('https://127.0.0.1:8443/api/health',context=ssl._create_unverified_context(),timeout=4)")
websvc['ports'] = [f'{host}:{int(args.port)}:8443']
worker = service('worker',"import socket; s=socket.socket(socket.AF_UNIX); s.settimeout(3); s.connect('/run/mediabox/worker.sock')")
worker.update(group_add=[args.gid],network_mode='host',stop_grace_period='3m')
worker['environment'].update(MB_ROOT=str(base/'appdata'), MB_ROOTS=json.dumps(roots),
    MB_PROJECTS=json.dumps(projects), MB_LEGACY=legacy, MB_WORKER='1', MB_MACHINE=args.machine, MB_GID=args.gid, MB_VERSION=args.version, MB_RELEASE=args.release)
worker['volumes'] += [bind(base/'appdata'), bind('/var/run/docker.sock'), bind('/etc/localtime',readonly=True),
                      bind('/proc/1/mountinfo','/host/mountinfo',True)]
if legacy:
    worker['volumes'].append(bind(legacy,readonly=True))
for path in projects:
    worker['volumes'].append(bind(path,readonly=True))
for path in roots:
    worker['volumes'].append(bind(path))
for path in args.device:
    worker['volumes'].append(bind(path,'/host/uuid' if path=='/dev/disk/by-uuid' else path,True))
write(settings,json.dumps(dict(host=str(host),port=int(args.port),base=str(base),roots=roots,legacy=legacy,projects=projects))+'\n')
write(root/'compose.yaml',json.dumps(dict(services=dict(worker=worker,web=websvc)),indent=2)+'\n')

