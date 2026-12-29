"""Mediabox operator menu and noninteractive CLI. No running management process."""
import argparse
import base64
import datetime
import fcntl
import getpass
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager

import engine
import integrations
import recovery
from settings import (ROOT, CLIENTS, PATHS, addresses, catalog, defaults, mount_ids,
                      preset, read_env, require, resolve, validate)

ACTIONS = {
    'install':'Set up a new server', 'import':'Copy from a stopped legacy installation',
    'status':'View containers and ports', 'edit':'Change services',
    'settings':'Storage, network, Plex and credentials', 'connect':'Connect applications',
    'doctor':'Check configuration and storage', 'update':'Review and update images',
    'logs':'Recent service logs', 'backup':'Back up settings and apps',
    'restore':'Restore a verified backup', 'start':'Start services', 'stop':'Stop services',
    'restart':'Restart services', 'reset':'Remove containers, keep app data',
    'catalog':'Explore all services', 'quit':'Exit'}
EXTRA = ['add','remove','replace','plan','rebuild','link']
CONFIG = ROOT/'.env'


class Cancel(Exception):
    pass


def ask(label, default=''):
    require(sys.stdin.isatty(), 'An interactive terminal is required for '+label)
    answer = input(label + (f' [{default}]' if default else '') + ' › ').strip()
    if answer.lower() in (':q',':cancel'):
        raise Cancel
    return answer or default


def pick(title, options, default=None):
    keys = list(options)
    default = default or keys[0]
    if shutil.which('whiptail') and sys.stdin.isatty() and sys.stdout.isatty() and os.getenv('TERM','dumb') != 'dumb':
        h = min(22,shutil.get_terminal_size().lines-1)
        w = min(92,shutil.get_terminal_size().columns-1)
        if h>=12 and w>=58:
            args = ['whiptail','--title','Mediabox','--default-item',default,'--menu',title,
                    str(h),str(w),str(min(h-8,len(keys)))]
            for key in keys:
                args += [key,options[key]]
            p = subprocess.run(args,stderr=subprocess.PIPE,text=True)
            if p.returncode or p.stderr not in keys:
                raise Cancel
            return p.stderr
    print('\n'+title)
    for i,key in enumerate(keys,1):
        print(f' {i:2}  {key:16} {options[key]}')
    while True:
        answer = ask('Choose a number or name, :q cancels',default)
        if answer in options:
            return answer
        if answer.isdigit() and 1<=int(answer)<=len(keys):
            return keys[int(answer)-1]


def show_catalog(apps):
    for name,m in sorted(apps.items(),key=lambda item:(item[1].get('category',''),item[0])):
        print(f"{name:18} {m['description']}  {m.get('risk','')}")


def edit(ids, apps):
    current = list(ids)
    while True:
        print('\nSelected:', ', '.join(current) or 'none', flush=True)
        options = {'apply':'Review this selection','cancel':'Discard changes'}
        groups = sorted(set(m['category'] for m in apps.values()))
        for i,g in enumerate(groups,1):
            names = [n for n,m in apps.items() if m['category']==g and n in current]
            options[str(i)] = g + (' · '+', '.join(names) if names else '')
        choice = pick('Customize your services',options)
        if choice=='apply':
            return current
        if choice=='cancel':
            raise Cancel
        group = groups[int(choice)-1]
        while True:
            choices = {'done':'Return to all categories'}
            for key,m in apps.items():
                if m['category']==group:
                    choices[key] = ('[x] ' if key in current else '[ ] ')+m['description']+' '+m.get('risk','')
            k = pick(group+' — toggle a service', choices)
            if k=='done':
                break
            if k in current:
                current.remove(k)
            else:
                current.append(k)
                if k in ('homer','dashy'):
                    current = [s for s in current if s==k or s not in ('homer','dashy')]


def choose(args, apps):
    if args.items:
        return args.items
    kind = args.preset or pick('How will you use this server?',{
        'essential':'Stream an existing library · 1 service',
        'standard':'Movies and TV automation · 5 services',
        'family':'Automation plus Seerr requests · 6 services',
        'custom':'Choose individual services'},'standard')
    if kind=='custom':
        return edit([],apps)
    server = args.server or pick('Choose a player',{'plex':'Plex','jellyfin':'Jellyfin','emby':'Emby'})
    client = args.client
    if kind!='essential' and not client:
        client = pick('Choose a downloader',{'sabnzbd':'Usenet','qbittorrentvpn':'qBittorrent with PIA',
                      'delugevpn':'Deluge with PIA','nzbget':'NZBGet'})
    return preset(kind,server,client)


def configure(env,ids,apps,args,review=False):
    lan = addresses()
    ip = args.ip or env.get('IP_ADDRESS',next(iter(lan)))
    if review and not args.yes and (len(lan)>1 or ip not in lan or args.action=='settings'):
        ip = pick('LAN address for media services',lan,ip if ip in lan else None)
    if review and not args.yes:
        layout = pick('Where is your media?',{
            'keep':'Keep current paths' if args.action!='install' else 'Use the local content folder',
            'single':'One existing or new library folder',
            'custom':'Set each path separately (multiple disks)'})
        if layout=='single':
            base=Path(ask('Full path to library',str(ROOT/'content'))).expanduser()
            for k,folder in PATHS.items():
                env[k]=str(base/folder)
        if layout=='custom':
            labels={'DLDIR':'Downloads','TVDIR':'TV shows','MOVIEDIR':'Movies','MUSICDIR':'Music','MISCDIR':'Other media'}
            for k in PATHS:
                env[k]=ask(labels[k]+' folder',env[k])
    require(ip in lan,'Choose an IPv4 address on this host with --ip.')
    env.update(IP_ADDRESS=ip,CIDR_ADDRESS=lan[ip])
    env['MEDIABOX_SERVICES']=' '.join(ids)
    if args.gpu:
        env['PLEX_GPU']=args.gpu
    if 'plex' in ids and review and not args.yes:
        env['PLEX_GPU'] = pick('Plex transcoding',{'none':'Software','intel':'Intel Quick Sync','nvidia':'NVIDIA'},env['PLEX_GPU'])
        if args.action=='settings':
            env['PMSTAG'] = pick('Plex channel',{'latest':'Container release','public':'Public','beta':'Plex Pass beta'},env['PMSTAG'])
    keys = set()
    for name in ids:
        keys.update(apps[name].get('config_requires','').split(','))
    if 'SPEEDTEST_KEY' in keys and not env.get('SPEEDTEST_KEY'):
        env['SPEEDTEST_KEY']='base64:'+base64.b64encode(secrets.token_bytes(32)).decode()
    for k in ('PIAUNAME','PIAPASS','MINIO_PASS','DUPLICATI_PASS','SQLITE_PASS','DUPLICATI_KEY'):
        if k not in keys:
            if k != 'DUPLICATI_KEY':
                env.pop(k,None)
            continue
        if args.action=='plan':
            env.setdefault(k,'placeholder-for-plan')
            continue
        if k=='DUPLICATI_KEY' and not env.get(k):
            if (ROOT/'duplicati').is_dir() or args.action=='import':
                require(sys.stdin.isatty(), 'Enter the original Duplicati settings key interactively.')
                env[k]=getpass.getpass('Existing Duplicati settings encryption key: ')
                require(env[k],'Original key required.')
            else:
                env[k]=secrets.token_hex(32)
        if not env.get(k) or (args.action=='settings' and not args.yes and k!='DUPLICATI_KEY'):
            require(sys.stdin.isatty(), f'Run in a terminal to enter {k}.')
            answer=getpass.getpass(k+(' [Enter keeps existing]' if env.get(k) else '')+': ')
            env[k]=answer or env.get(k,'')
            require(env[k].isprintable() and env[k], 'Missing or unsupported credential')
    if 'MINIO_PASS' in keys:
        require(len(env['MINIO_PASS']) >= 8,'MinIO requires at least 8 characters.')
    validate(env,apps)


def approve(args,question):
    if not args.yes and ask(question+' [y/N]').lower() not in ('y','yes'):
        raise Cancel


def current(apps):
    if not CONFIG.exists():
        require(not CONFIG.is_symlink(), 'Do not link private settings.')
        require(not any((ROOT/x).exists() for x in ['docker-compose.yml','.mediabox_state','.images.json','.mounts.json']),
                'Partial or legacy state found. Use restore or import to a separate checkout.')
        return None
    require(not CONFIG.is_symlink() and CONFIG.stat().st_mode & 0o077 == 0,
            'Private settings required. For a legacy installation, import into a separate checkout.')
    env = read_env(CONFIG)
    return engine.Stack(env,apps,ROOT/'.images.json')


def review_plan(env,ids,apps,old,args):
    before = old.ids if old else []
    print('\nProject',env['COMPOSE_PROJECT_NAME'],'on',env['IP_ADDRESS'])
    print('Add:',', '.join(s for s in ids if s not in before) or 'none')
    print('Remove:',', '.join(s for s in before if s not in ids) or 'none')
    for k in PATHS:
        print(f'  {k:12} {env[k]}')
    model = engine.Stack(env,apps).model()
    for name,service in model.items():
        ports = ', '.join(f"{x.get('host_ip','*')}:{x['published']}/{x.get('protocol','tcp')}"
                          for x in service.get('ports',[]))
        writes = ', '.join(v['target'] for v in service.get('volumes',[]) if not v.get('read_only'))
        print(f"  {name}  {service['image']}  {ports}  writable: {writes or 'none'}")
        if any('docker.sock' in v.get('source','') for v in service.get('volumes',[])):
            print('    Docker socket access grants control over this host.')
        risk=apps[name].get('risk')
        if risk:
            print(f'    {risk.upper()} · review ECOSYSTEM.md before enabling.')
            if name not in before and args.action!='plan':
                require(args.allow_risk or not args.yes, 'Review these modules and pass --allow-risk explicitly.')
        if name=='minio':
            print('    Silo is an independent fork. Import objects separately into its new directory.')
    if old:
        print('A verified backup will pause the stack before deployment.')
    for s in set(ids) & {'delugevpn','qbittorrentvpn'}:
        print(s,'requires PIA and an OpenVPN profile.')
    if old and set(old.ids)-set(ids):
        print('Removing a service retains its application data.')


def legacy_env(info,env,apps):
    require(not info['running'], 'Stop the old project before importing.')
    data = read_env(info['env'],legacy=True)
    for key in PATHS:
        if data.get(key):
            path = (info['root']/data[key]).resolve()
            require(path.is_dir(),f'Check legacy path {path}')
            env[key] = str(path)
    for key in ('PIAUNAME','PIAPASS','TZ','PMSTAG','PLEX_GPU'):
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


def change(args,apps,old):
    act = args.action
    origin = None
    if not old:
        require(act in ('install','import','plan'), 'Install or import first.')
        lan = addresses()
        ip = next(iter(lan))
        env = defaults(ROOT,ip,lan[ip])
        if args.project:
            env['COMPOSE_PROJECT_NAME']=args.project
        if act=='import':
            require(len(args.items)==1,'Supply the old installation directory.')
            origin = Path(args.items[0]).expanduser()
            info = recovery.inspect_legacy(origin)
            ids = legacy_env(info,env,apps)
            if not args.yes:
                ids = edit(ids,apps)
        else:
            ids = choose(args,apps)
    else:
        require(act not in ('install','import'), 'Already installed. Choose edit, settings or restore.')
        env = old.env.copy()
        ids = old.ids.copy()
        if act=='edit':
            ids = edit(ids,apps)
        if act=='plan' and (args.items or args.preset):
            ids = choose(args,apps)
        if act in ('remove','replace','add'):
            require(args.items, 'Specify service names.')
            if act=='replace':
                require(len(args.items)==2,'Use replace OLD NEW.')
            drop = args.items if act=='remove' else args.items[:1] if act=='replace' else []
            require(set(drop)<=set(ids),'Service is not installed.')
            ids = [n for n in ids if n not in drop]
            if act!='remove':
                ids.extend(args.items[len(drop):])
            require(not set(drop).intersection(resolve(ids,apps)), 'Another service requires this module.')
    ids = resolve(ids,apps)
    configure(env,ids,apps,args,not old or act=='settings')
    if old and env == old.env and act in ('edit','add','settings'):
        print('No changes.')
        return
    review_plan(env,ids,apps,old,args)
    if act=='plan':
        mount_ids(env)
        return
    approve(args,'Apply this plan?')
    engine.deploy(env,apps,old,act=='update',origin)
    show_links(env,ids,apps)


def show_links(env,ids,apps):
    for name in ids:
        url=apps[name].get('homer_url','')
        if url.startswith(('http://locip:', 'https://locip:')):
            print(f"  {name:18} {url.replace('locip',env['IP_ADDRESS'])}")
        elif name in ('dashy','homer'):
            print(f"  {name:18} http://{env['IP_ADDRESS']}/")
        elif apps[name].get('port') and apps[name].get('risk'):
            print(f"  {name:18} local host port {apps[name]['port']}")


def restore(args,apps,old):
    path = Path(args.items[0] if args.items else ask('Backup directory')).expanduser()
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
    approve(args,f"Restore {path} and start {', '.join(target.ids)}?")
    if old:
        engine.snapshot(old,restart=False)
        old.call('down')
    recovery.restore(ROOT,path)
    restored = current(apps)
    integrations.dashboards(ROOT,restored.ids,restored.env)
    restored.up()
    print('Restore verified. Check playback and application databases.')


def operate(args,apps):
    act = args.action
    if act=='catalog':
        show_catalog(apps)
        return
    if act=='link':
        link=Path.home()/'.local/bin/mediabox'
        link.parent.mkdir(parents=True,exist_ok=True)
        if not link.is_symlink() or link.resolve()!=ROOT/'mediabox.sh':
            link.symlink_to(ROOT/'mediabox.sh')
        print('Linked',link,'— include ~/.local/bin on PATH.')
        return
    require(os.geteuid()!=0, 'Run Mediabox as your regular Docker user.')
    engine.local_docker()
    old = current(apps) if act!='restore' or CONFIG.exists() else None
    if old:
        engine.check_project(old.env)
    if act=='restore':
        return restore(args,apps,old)
    if act in ('install','import','add','remove','replace','edit','settings','plan','update','rebuild'):
        return change(args,apps,old)
    require(old, 'Install or import first.')
    ids = old.ids
    require(set(args.items)<=set(ids),'Use an installed service name.')
    if act=='status':
        old.call('ps','-a')
        show_links(old.env,ids,apps)
    elif act=='logs':
        old.call('logs','--tail','100',*args.items)
    elif act=='stop':
        old.call('stop', *args.items)
    elif act=='backup':
        approve(args,'Pause services and make a private local backup?')
        engine.snapshot(old)
    elif act=='reset':
        approve(args,'Back up and remove project containers? Settings, media and app data stay on disk.')
        engine.snapshot(old,restart=False)
        old.call('down')
        location=ROOT/'backups'/('reset-'+str(time.time_ns()))
        location.mkdir(mode=0o700)
        for name in recovery.CONTROLS:
            (ROOT/name).rename(location/name)
        print('Containers removed. Settings archived in',location)
    else:
        engine.verify_mounts(old)
        require(addresses().get(old.env['IP_ADDRESS'])==old.env['CIDR_ADDRESS'],'LAN changed. Use settings.')
        old.model()
        engine.check_hardware(old.env,ids)
        if act=='start':
            if args.items:
                old.call('up','-d','--wait',*args.items)
            else:
                old.up()
        elif act=='restart':
            old.call('restart',*args.items)
        elif act in ('doctor','connect'):
            old.call('ps','-a')
            running=set(old.call('ps','--status','running','--services',capture=True).split())
            require(set(ids)<=running,'Start missing services before checking connections.')
            env=old.env.copy()
            preview=integrations.connect(ROOT,ids,env)
            for line in preview:
                print(line)
            if act=='connect' and any(line.startswith('Plan:') for line in preview):
                approve(args,'Add missing supported connections without replacing existing ones?')
                clients = [c for c in CLIENTS if c in ids and c!='sabnzbd' and
                           any(line.startswith('Plan:') and f'to {c} ' in line for line in preview)]
                if clients and sys.stdin.isatty():
                    name=pick('Downloader to connect',{n:n for n in clients}) if len(clients)>1 else clients[0]
                    env['CLIENT_ID']=name
                    if name!='delugevpn':
                        env['CLIENT_USER']=ask('Web UI username','admin')
                    env['CLIENT_PASS']=getpass.getpass('Web UI password (session only): ')
                for line in integrations.connect(ROOT,ids,env,apply=True):
                    print(line)


@contextmanager
def locked():
    fd=os.open(ROOT/'.mediabox.lock',os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'r+'):
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('Another Mediabox operation is running.') from None
        yield


def execute(args,apps):
    with locked():
        result='stopped'
        try:
            operate(args,apps)
            result='finished'
        except Cancel:
            print('Cancelled.')
            return 2
        except (OSError,ValueError,RuntimeError,KeyError,TypeError,subprocess.SubprocessError) as error:
            print('Mediabox stopped:',error,file=sys.stderr)
            return 1
        finally:
            try:
                fd=os.open(ROOT/'install.log',os.O_WRONLY|os.O_APPEND|os.O_CREAT|os.O_NOFOLLOW,0o600)
                with os.fdopen(fd,'a') as f:
                    print(datetime.datetime.now().isoformat(timespec='seconds'),args.action,
                          result,file=f)
            except OSError:
                print('Could not write the local activity log.',file=sys.stderr)
    return 0


def main():
    parser=argparse.ArgumentParser(description='Mediabox · run without arguments for the menu.')
    parser.add_argument('action',nargs='?',choices=[k for k in ACTIONS if k!='quit']+EXTRA)
    parser.add_argument('items',nargs='*',help='services or snapshot/legacy directory')
    parser.add_argument('--preset',choices=['essential','standard','family','custom'])
    parser.add_argument('--server',choices=['plex','jellyfin','emby'])
    parser.add_argument('--client',choices=CLIENTS)
    parser.add_argument('--gpu',choices=['none','intel','nvidia'])
    parser.add_argument('--project')
    parser.add_argument('--ip')
    parser.add_argument('--yes',action='store_true',help='Approve reviewed changes without interactive confirmation')
    parser.add_argument('--allow-risk',action='store_true',help='Allow requested legacy or administrative modules')
    parser.add_argument('--debug',action='store_true')
    args = parser.parse_intermixed_args()
    engine.DEBUG=args.debug
    apps = catalog()
    if args.action:
        return execute(args,apps)
    require(sys.stdin.isatty(), 'Specify an action or run interactively.')
    while True:
        hide={'install','import'} if CONFIG.exists() else set(ACTIONS)-{'install','import','restore','catalog','quit'}
        try:
            args.action = pick('Mediabox · choose an action',{k:v for k,v in ACTIONS.items() if k not in hide})
            if args.action=='quit':
                break
            args.items=[ask('Legacy installation path')] if args.action=='import' else []
            execute(args,apps)
            input('Press Enter for the menu.')
        except Cancel:
            break
    return 0


if __name__=='__main__':
    os.umask(0o077)
    try:
        sys.exit(main())
    except (KeyboardInterrupt,EOFError):
        sys.exit(130)
    except (OSError,ValueError) as e:
        sys.exit(str(e))
