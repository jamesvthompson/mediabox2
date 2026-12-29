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

import benchmark
import engine
import hardware
import first_run
import storage
import vpncheck
import integrations
import recovery
from settings import (ROOT, CLIENTS, EXCLUSIVE, PATHS, addresses, catalog, defaults, mount_ids,
                      preset, read_env, require, resolve, validate)

ACTIONS = {
    'install':'Set up a new server', 'import':'Copy from a stopped legacy installation',
    'setup':'Finish first-time setup', 'status':'View containers and ports', 'edit':'Change services',
    'settings':'Storage, network, encoders, backups and accounts', 'connect':'Connect applications',
    'doctor':'Check configuration and storage', 'update':'Review and update images',
    'logs':'Recent service logs', 'backup':'Back up settings and apps',
    'restore':'Restore a verified backup', 'start':'Start services', 'stop':'Stop services',
    'restart':'Restart services', 'reset':'Remove containers, keep app data',
    'drives':'List mounted media drives', 'backups':'Review space and automatic backups',
    'benchmark':'Measure application performance', 'gpu-test':'Test the video encoder',
    'vpn-check':'Check VPN routes and public addresses',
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
    default = default if default in options else keys[0]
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
    names = {key.casefold():key for key in keys}
    for i,key in enumerate(keys,1):
        print(f' {i:2}  {key:16} {options[key]}')
    while True:
        answer = ask('Choose a number or name, :q cancels',default).casefold()
        if answer.isdecimal() and len(answer)<=len(str(len(keys))) and 1<=int(answer)<=len(keys):
            return keys[int(answer)-1]
        if answer in names:
            return names[answer]
        print('Choose one of the numbers or names shown above.')


def show_catalog(apps):
    for name,m in sorted(apps.items(),key=lambda item:(item[1].get('category',''),item[0])):
        print(f"{name:18} {m['description']}  {m.get('risk','')}")


def edit(ids, apps):
    current = list(dict.fromkeys(ids))
    groups = sorted({m['category'] for m in apps.values()})
    while True:
        print('\nSelected:', ', '.join(current) or 'none', flush=True)
        options = {'apply':'Review this selection','cancel':'Discard changes'} if current else {}
        for group in groups:
            names = [n for n,m in apps.items() if m['category']==group]
            active = [n for n in names if n in current]
            options[group] = ', '.join(active) if active else f'{len(names)} available'
        if not current:
            options['cancel'] = 'Discard changes'
        group = pick(f'Customize your services · {len(current)} selected',options)
        if group=='apply':
            try:
                return resolve(current,apps)
            except ValueError as error:
                pick(str(error),{'back':'Return to service selection'})
                continue
        if group=='cancel':
            raise Cancel
        while True:
            choices = {'done':'Return to all categories'}
            for key,m in apps.items():
                if m['category']==group:
                    risk = f"[{m['risk']}] " if m.get('risk') else ''
                    choices[key] = ('[x] ' if key in current else '[ ] ')+risk+m['description']
            k = pick(group+' — toggle a service', choices)
            if k=='done':
                break
            if k in current:
                dependents = [s for s in current if s!=k and k in resolve([s],apps)]
                if dependents and pick(f"{', '.join(dependents)} requires {k}",{
                        'keep':'Keep the current selection',
                        'remove':'Deselect these services and keep their data'})!='remove':
                    continue
                current = [s for s in current if s!=k and s not in dependents]
                continue
            try:
                additions = [s for s in resolve([k],apps) if s not in current]
            except ValueError as error:
                pick(str(error),{'back':'Return to service selection'})
                continue
            if len(additions)>1 and pick(f"{k} requires {', '.join(additions[1:])}",{
                    'add':'Select these services together',
                    'keep':'Keep the current selection'})!='add':
                continue
            conflicts = [s for s in current if any(k in pair and s in pair for pair in EXCLUSIVE)]
            if conflicts and pick(f"Replace {', '.join(conflicts)} with {k}?",{
                    'keep':'Keep the current selection',
                    'replace':'Change selection and keep existing data'})!='replace':
                continue
            current = [s for s in current if s not in conflicts] + additions


def choose(args, apps):
    if args.items:
        require(args.preset in (None,'custom') and not args.server and not args.client,
                'Choose a preset with a player or list individual services.')
        return args.items
    kind = args.preset or pick('How will you use this server?',{
        'essential':'Stream an existing library · 1 service',
        'standard':'Movies and TV automation · 5 services',
        'family':'Automation plus Seerr requests · 6 services',
        'custom':'Choose individual services'},'essential')
    if kind=='custom':
        require(not args.server and not args.client,'Choose the player and downloader in the Custom menu.')
        return edit([],apps)
    require(kind!='essential' or not args.client,'Choose Standard or Family to include a downloader.')
    server = args.server or pick('Choose a player',{'jellyfin':'Jellyfin · guided local account','plex':'Plex · sign in through the browser','emby':'Emby · use the browser wizard'})
    client = args.client
    if kind!='essential' and not client:
        client = pick('Choose a downloader',{'sabnzbd':'SABnzbd · Usenet account',
                      'nzbget':'NZBGet · Usenet account','qbittorrentvpn':'qBittorrent · PIA and OpenVPN',
                      'delugevpn':'Deluge · PIA and OpenVPN'})
    return preset(kind,server,client)


def library_paths(folder,keys=PATHS):
    """Use existing common folder names without silently picking between two libraries."""
    base = Path(folder).expanduser()
    require(base.is_absolute() and base != Path('/') and '..' not in base.parts,
            'Choose an absolute library folder below the filesystem root.')
    aliases = {'TVDIR':('tvshows','tv shows'), 'MUSICDIR':('mp3',)}
    entries = list(base.iterdir()) if base.is_dir() else []
    result = {}
    for key in keys:
        default=PATHS[key]
        names = (default, *aliases.get(key, ()))
        matches = [p for p in entries if p.name.lower() in names and p.is_dir()]
        require(len(matches) <= 1, f'Multiple {default} folders in {base}. Set each path separately.')
        result[key] = str(matches[0] if matches else base/default)
    return result


def configure(env,ids,apps,args,review=False):
    lan = addresses()
    ip = args.ip or env.get('IP_ADDRESS',next(iter(lan)))
    prompt = review and not args.yes and args.action != 'plan'
    if not args.ip and len(lan)>1 and args.action in ('install','import') and args.yes:
        raise ValueError('Multiple interfaces found. Use --ip with one of '+', '.join(lan))
    if prompt and not args.ip and (len(lan)>1 or ip not in lan or args.action=='settings'):
        ip = pick('LAN address for media services',lan,ip if ip in lan else None)
    selected_drives=None
    if args.media_root:
        require(args.action in ('install','settings','plan'), 'Use --media-root with install, plan or settings.')
        env.update(library_paths(args.media_root))
    elif prompt:
        selected_drives=storage.choose(env,args.action=='install',pick,ask,library_paths)
    require(ip in lan,'Choose an IPv4 address on this host with --ip.')
    env.update(IP_ADDRESS=ip,CIDR_ADDRESS=lan[ip])
    env['MEDIABOX_SERVICES']=' '.join(ids)
    players=[app for app in ids if app in hardware.PLAYERS]
    if args.gpu:
        require(players,'Select Plex or Jellyfin to configure an encoder.')
        for player in players:
            env[player.upper()+'_GPU']=args.gpu
    if prompt:
        detected=hardware.available()
        labels={'none':'Software (no special hardware required)','intel':'Intel VA-API',
                'amd':'AMD VA-API','nvidia':'NVIDIA NVENC'}
        for player in players:
            if not args.gpu and (detected or hardware.mode(env,player)!='none'):
                options={k:labels[k] for k in ('none',*detected)}
                if player=='plex' and 'amd' in options:
                    options['amd']+=' (experimental in Plex)'
                env[player.upper()+'_GPU']=pick(player.title()+' transcoding',options,hardware.mode(env,player))
        if 'plex' in ids and args.action=='settings':
            env['PMSTAG'] = pick('Plex channel',{'latest':'Container release','public':'Public','beta':'Plex Pass beta'},env['PMSTAG'])
    count=getattr(args,'keep_backups',None)
    if count is not None:
        require(args.action in ('install','settings','plan'), 'Use --keep-backups with install, plan or settings.')
        env['BACKUP_KEEP']=str(count)
    elif args.action=='settings' and prompt:
        env['BACKUP_KEEP']=ask('Automatic backups to retain (1–100 or 0 for all)',env.get('BACKUP_KEEP','0'))
    recovery.keep_count(env)
    keys = set()
    for name in ids:
        keys.update(apps[name].get('config_requires','').split(','))
    if 'tdarr-node' in ids:
        if not env.get('TDARR_API_KEY'):
            env['TDARR_API_KEY']='tapi_'+secrets.token_hex(24)
        if not env.get('TDARR_ADMIN_PASS'):
            if args.action=='plan':
                env['TDARR_ADMIN_PASS']='placeholder-for-plan'
            else:
                require(sys.stdin.isatty(), 'Set the first Tdarr admin password in a terminal.')
                password=getpass.getpass('Choose a Tdarr admin password (existing accounts stay unchanged): ')
                require(password and password.isprintable(), 'Enter a non-empty Tdarr password.')
                env['TDARR_ADMIN_PASS']=password
    else:
        env.pop('TDARR_API_KEY',None)
        env.pop('TDARR_ADMIN_PASS',None)
    if 'SPEEDTEST_KEY' in keys and not env.get('SPEEDTEST_KEY'):
        data = ROOT/'speedtest/current'
        if args.action!='plan' and data.is_dir() and any(data.iterdir()):
            require(sys.stdin.isatty(), 'Retained Speedtest data. Restore a backup or enter the original SPEEDTEST_KEY interactively.')
            key = getpass.getpass('Original Speedtest application key (from the old .env): ')
            require(key.startswith('base64:') and len(base64.b64decode(key[7:],validate=True))==32,
                    'Use the saved base64 Speedtest application key.')
            env['SPEEDTEST_KEY']=key
        else:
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
    return selected_drives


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
    keep=recovery.keep_count(env)
    print('Automatic restore points to retain:',keep or 'all','· manual backups always kept')
    for player in ids:
        if player in hardware.PLAYERS:
            print(player.title(),'encoder:',hardware.mode(env,player) if hardware.mode(env,player)!='none' else 'software')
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
        if act in ('install','plan'):
            env['BACKUP_KEEP']='3'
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
    if act in ('install','add','edit','replace') and 'jellyfin' in ids and not (ROOT/'jellyfin').exists():
        env['JELLYFIN_NEW']='1'
    selected_drives=configure(env,ids,apps,args,not old or act=='settings')
    if old and env == old.env and act in ('edit','add','settings'):
        print('No changes.')
        return
    planned=mount_ids(env)
    for key,identity in (selected_drives or {}).items():
        require(planned[key][2:]==identity,f'Selected disk changed for {env[key]}. Check the mount and retry.')
    review_plan(env,ids,apps,old,args)
    if act=='plan':
        return
    approve(args,'Apply this plan?')
    engine.deploy(env,apps,old,act=='update',origin,planned=planned)
    if act in ('install','add','import','update','replace','edit'):
        benchmark.startup(current(apps),apps)
    if act=='install' and not args.yes and sys.stdin.isatty():
        if pick('Apps installed. Finish setting them up?',{
                'now':'Walk me through sign-in and libraries',
                'later':'Later · run ./mediabox.sh setup'})=='now':
            finish_setup(current(apps),args,apps)
            return
    show_links(env,ids,apps)
    if act in ('install','add','edit','replace','import','settings'):
        for line in integrations.next_steps(ids):
            print(line)
    if act in ('install','import','add'):
        print('Next time, run ./mediabox.sh setup for guided first-run steps.')


def show_links(env,ids,apps):
    for name in ids:
        url=apps[name].get('homer_url','')
        if url.startswith(('http://locip:', 'https://locip:')):
            print(f"  {name:18} {url.replace('locip',env['IP_ADDRESS'])}")
        elif name in ('dashy','homer'):
            print(f"  {name:18} http://{env['IP_ADDRESS']}/")
        elif apps[name].get('port'):
            scheme='https' if name in ('sqlitebrowser','portainer') else 'http'
            path='/filebrowser/' if name=='filebrowser' else '/'
            print(f"  {name:18} {scheme}://127.0.0.1:{apps[name]['port']}{path}  (server only)")
        elif name=='tdarr-node':
            print(f"  {name:18} Manage this worker in Tdarr")
        elif name=='watchtower':
            print(f"  {name:18} Monitor only. See logs watchtower")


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
    engine.check_hardware(env,target.ids,profile_root=data.absolute())
    approve(args,f"Restore {path} and start {', '.join(target.ids)}?")
    if old:
        recovery.check_space(ROOT,old.ids)
        engine.snapshot(old,restart=False)
        old.call('down')
    recovery.restore(ROOT,path)
    restored = current(apps)
    integrations.dashboards(ROOT,restored.ids,restored.env)
    if 'MB_STORAGE' in restored.env:
        engine.verify_mounts(restored)
    restored.up()
    print('Restore verified. Check playback and application databases.')


def check_new_host(apps):
    """An optional first-run check. Never install packages, pull or start containers."""
    missing = [name for name in ('docker','ip','findmnt') if not shutil.which(name)]
    require(not missing, 'Missing commands: '+', '.join(missing)+
            '. See New installation in README.md for Docker, iproute2 and util-linux.')
    try:
        engine.local_docker()
    except (OSError, RuntimeError, ValueError) as error:
        raise ValueError('Check docker info and docker compose version as this user. '+str(error)) from None
    lan = addresses()
    print('Local Docker Engine and Compose are available.')
    print('Available addresses:', ', '.join(lan))
    if len(lan)>1:
        print('Choose the LAN address during setup or specify --ip.')
    print('Local storage:', ROOT/'content', f'({shutil.disk_usage(ROOT).free//2**30} GiB free on this disk)')
    print('Menu:', 'Whiptail or text' if shutil.which('whiptail') else 'text')
    if not (shutil.which('openssl') and Path('/dev/net/tun').exists()):
        print('Optional VPN clients require OpenSSL and /dev/net/tun.')
    print(f'{len(apps)} apps available. Run ./mediabox.sh install to choose your services.')


def operate(args,apps):
    act = args.action
    if act=='drives':
        return storage.listing()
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
    if act=='doctor' and not CONFIG.exists():
        current(apps)  # Report partial or legacy installations before suggesting install.
        return check_new_host(apps)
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
    if act=='backups':
        return recovery.report(ROOT,ids)
    if act=='benchmark':
        benchmark.collect(old,apps,args.samples)
        return
    if act=='gpu-test':
        return hardware.check(old,args.gpu)
    if act=='vpn-check':
        require(set(ids)&set(vpncheck.CLIENTS),'No VPN client is installed.')
        approve(args,vpncheck.NOTICE)
        return vpncheck.check(old,args.items)
    if act=='setup':
        engine.verify_mounts(old)
        return finish_setup(old,args,apps)
    if act=='status':
        old.call('ps','-a')
        show_links(old.env,ids,apps)
    elif act=='logs':
        old.call('logs','--tail','100',*args.items)
    elif act=='stop':
        old.call('stop', *args.items)
    elif act=='backup':
        recovery.check_space(ROOT,ids)
        approve(args,'Pause services and make a private local backup?')
        engine.snapshot(old)
    elif act=='reset':
        approve(args,'Back up and remove project containers? Settings, media and app data stay on disk.')
        recovery.check_space(ROOT,ids)
        engine.snapshot(old,restart=False)
        old.call('down')
        location=ROOT/'backups'/('reset-'+str(time.time_ns()))
        location.mkdir(mode=0o700)
        for name in recovery.CONTROLS:
            (ROOT/name).rename(location/name)
        history=location.parent/('.history-'+old.env['COMPOSE_PROJECT_NAME']+'.json')
        if history.is_file() and not history.is_symlink():
            history.rename(location/history.name)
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
            old.wait_started(args.items or old.ids)
        elif act in ('doctor','connect'):
            old.call('ps','-a')
            running=set(old.call('ps','--status','running','--services',capture=True).split())
            require(set(ids)<=running,'Start missing services before checking connections.')
            connections(old,args,act=='connect')


def connections(old,args,apply):
    ids=old.ids
    env=old.env.copy()
    preview=integrations.connect(ROOT,ids,env)
    for line in preview:
        print(line)
    if apply and any(line.startswith('Plan:') for line in preview):
        approve(args,'Add missing supported connections without replacing existing ones?')
        clients = [c for c in CLIENTS if c in ids and c!='sabnzbd' and
                   any(line.startswith('Plan:') and f'to {c} ' in line for line in preview)]
        if clients and sys.stdin.isatty():
            name=pick('Downloader to connect',{n:n for n in clients}) if len(clients)>1 else clients[0]
            env['CLIENT_ID']=name
            if name!='delugevpn':
                env['CLIENT_USER']=ask('Web UI username','admin')
            env['CLIENT_PASS']=getpass.getpass('Web UI password (session only): ')
        preview=integrations.connect(ROOT,ids,env,apply=True)
        for line in preview:
            print(line)
    require(not any(line.startswith('Review:') for line in preview),
            'Review the connection errors above and rerun after correcting them.')


def finish_setup(stack,args,apps):
    ids=stack.ids
    host=stack.env['IP_ADDRESS']
    require(addresses().get(host)==stack.env['CIDR_ADDRESS'],'LAN changed. Review settings first.')
    running=set(stack.call('ps','--status','running','--services',capture=True).split())
    require(set(ids)<=running,'Start missing services before finishing setup.')
    show_links(stack.env,ids,apps)
    interactive=sys.stdin.isatty() and not args.yes
    if 'jellyfin' in ids:
        if interactive and stack.env.get('JELLYFIN_NEW')=='1':
            # Only use the application's published endpoint for this local checkout.
            port=stack.call('port','jellyfin','8096',capture=True).strip()
            require(port==f'{host}:8096','Check the Jellyfin port mapping before starting the wizard.')
            first_run.guide(host,pick,ask)
        else:
            print('Open Jellyfin in your browser to manage your administrator account and libraries.')
    print('First steps for your apps')
    for name in ids:
        print(f'  {name:18} {first_run.TIPS[name]}')
    if set(ids)&set(CLIENTS):
        print('Use /data/completed for completed downloads and /data/incomplete for temporary files.')
    if set(ids)&set(vpncheck.CLIENTS):
        print('Keep transfers paused until you verify your VPN. Run ./mediabox.sh vpn-check.')
    if 'seerr' in ids:
        for line in integrations.next_steps(ids):
            if line.startswith('Next: Seerr'):
                print(line)
    if set(ids)&{'sonarr','radarr'}:
        print('Finish first sign-in for each app before linking them.')
        if interactive and pick('Review library folders and supported connections?',{
                'link':'Review and add missing connections','later':'Later · run ./mediabox.sh connect'})=='link':
            connections(stack,args,True)
        else:
            print('Run ./mediabox.sh connect when ready.')
    if set(ids)&{'plex','emby','jellyfin'}:
        print('Check playback by opening a title from another device on your LAN.')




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
    parser=argparse.ArgumentParser(prog='mediabox.sh',description='Mediabox · run without arguments for the menu.')
    parser.add_argument('action',nargs='?',choices=[k for k in ACTIONS if k!='quit']+EXTRA)
    parser.add_argument('items',nargs='*',help='services or snapshot/legacy directory')
    parser.add_argument('--preset',choices=['essential','standard','family','custom'])
    parser.add_argument('--server',choices=['plex','jellyfin','emby'])
    parser.add_argument('--client',choices=CLIENTS)
    parser.add_argument('--gpu',choices=hardware.MODES)
    parser.add_argument('--keep-backups',type=int,help='Retain 1–100 automatic backups, or 0 for all')
    parser.add_argument('--samples',type=int,default=3,help='Number of benchmark samples (1–10)')
    parser.add_argument('--project')
    parser.add_argument('--ip',help='Local IPv4 address for published services')
    parser.add_argument('--media-root',metavar='PATH',help='Parent folder for media and downloads on install, plan or settings')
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
        hide={'install','import'} if CONFIG.exists() else set(ACTIONS)-{'install','import','restore','catalog','doctor','drives','quit'}
        try:
            menu = {k:v for k,v in ACTIONS.items() if k not in hide}
            if 'install' in menu:
                menu['doctor']='Check this computer before setup'
            else:
                selected=read_env(CONFIG).get('MEDIABOX_SERVICES','').split()
                if not set(selected)&set(vpncheck.CLIENTS):
                    menu.pop('vpn-check')
                if not set(selected)&set(hardware.PLAYERS):
                    menu.pop('gpu-test')
            args.action = pick('Mediabox · choose an action',menu,'status' if 'status' in menu else 'install')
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
