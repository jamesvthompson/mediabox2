"""Private, allowlisted manager API. Only the worker receives the Docker socket."""
import contextlib
import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import sys
import socketserver
import threading
import time
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlsplit

import advanced
import backup_tools
import guidance
import manager_upgrade
import network_tools
import benchmark
import compose
import stacks
import engine
import first_run
import hardware
import integrations
import project
import plex
import recovery
import releases
import volumes
import vpncheck
from settings import (ADMIN_KEYS, GENERATED, children, public, ROOT, project_root, SOURCE, PATHS, EXCLUSIVE, addresses, atomic, catalog, defaults,
                      encode, mount_ids, read_env, require, resolve)

HOST = os.environ.get('MB_HOST','')
LEGACY = os.environ.get('MB_LEGACY','')
PRIVATE = Path('/state')
APPS = catalog()
PUBLIC = public(APPS)
SECRETS = ADMIN_KEYS | network_tools.INPUTS | {'MB_DISKS','PIAUNAME','PIAPASS','SQLITE_PASS','MINIO_PASS','DUPLICATI_PASS',
           'DUPLICATI_KEY','SPEEDTEST_KEY','TDARR_ADMIN_PASS','TDARR_API_KEY','MB_REGION'}
SHAREABLE = {'jellyfin','plex','emby','audiobookshelf','navidrome',
             'seerr','overseerr','komga','jellyseerr','ombi'}
STORAGE = ('enabledPaths','extra','optimized','members')
ACTIONS = {'start','stop','restart','logs','doctor','benchmark','backup','backups',
           'restore','gpu-test','vpn-check','connect','jellyfin','probe','storage-check',
           'plex-claim','setup-task','scan-updates','backup-policy','recover','manager-update','manager-rollback','retire-storage'}
SOCKET = Path('/run/mediabox/worker.sock')
SNAPSHOT = re.compile(r'(?:auto-)?[0-9]{8}-[0-9]{6}-[a-z0-9_]{8}')
plans = {}
jobs = []
gate = threading.RLock()
journal = threading.RLock()
busy = threading.Event()
last_view = {}
# A draft belongs to the worker that served it. Never publish a plain digest
# of private settings, which include application credentials.
REVISION_KEY = secrets.token_bytes(32)


def initial():
    lan = addresses()
    require(HOST in lan, 'LAN address missing. Rerun install.sh with --ip.')
    env = defaults(project_root(ROOT),HOST,lan[HOST])
    env.update(COMPOSE_PROJECT_NAME=stacks.selected(), BACKUP_KEEP='3',
               DOCKERGRP=os.environ.get('MB_GID',env['DOCKERGRP']),
               HOSTNAME=os.environ.get('MB_MACHINE',env['HOSTNAME']))
    return env


def config(env):
    data = dict(enabledPaths=['MOVIEDIR','TVDIR','MUSICDIR','MISCDIR'],
                extra={},optimized=False,members={})
    data.update(json.loads(env.get('MB_STORAGE','{}')))
    ids = env.get('MEDIABOX_SERVICES','').split()
    revision = hashlib.blake2s(json.dumps(env,sort_keys=True).encode(),key=REVISION_KEY).hexdigest()
    return dict(revision=revision,services=[s for s in ids if s in PUBLIC], paths={k:env[k] for k in PATHS}, keep=recovery.keep_count(env),
                gpu=next((hardware.mode(env,s) for s in ids if s in hardware.PLAYERS),'none'),
                channel=env['PMSTAG'], shared=json.loads(env.get('MB_SHARED','[]')),**data)


def status(env):
    rows = engine.run(['docker','ps','-a','--filter',
        'label=com.docker.compose.project='+env['COMPOSE_PROJECT_NAME'],
        '--filter','label=com.docker.compose.project.working_dir='+str(project_root(ROOT)),
        '--format','{{.Label "com.docker.compose.service"}} {{.State}} {{.Status}}'],capture=True)
    result = {}
    for line in rows.splitlines():
        name, state, rest = line.split(' ',2)
        health = next((s for s in ('healthy','unhealthy','starting')
                       if '('+s+')' in rest or 'health: '+s in rest),'')
        result[name] = ('running' if state=='running' else 'stopped',health)
    return result


def application(name, env, states, household=False):
    meta = APPS[name]
    url = meta.get('url','')
    local = False
    if url.startswith(('http://{host}:', 'https://{host}:')):
        url = url.replace('{host}',env['IP_ADDRESS'])
    else:
        local = bool(meta.get('port'))
        scheme = 'https' if name in ('sqlitebrowser','portainer') else 'http'
        suffix = '/filebrowser/' if name=='filebrowser' else '/'
        url = scheme+'://127.0.0.1:'+meta['port']+suffix if local else ''
    status_, health = states.get(name,('missing',''))
    companions = children(name, APPS)
    if status_=='running' and any(states.get(s,('missing',''))[0]!='running' or
                                 states[s][1]=='unhealthy' for s in companions):
        health = 'unhealthy'
    moved = json.loads(env.get('MB_PORTS','{}')).get(name)
    if moved:
        url = url.replace(':'+meta['port'],':'+str(moved),1)
    icon = Path(meta.get('icon','')).name
    row = dict(id=name,name=meta.get('display_name') or meta['description'].split(' - ')[0],
               selected=name in env.get('MEDIABOX_SERVICES','').split(),url=url,
               icon=icon if icon and (SOURCE/'icons'/icon).is_file() else '',
               status=status_,health=health)
    if household:
        return row
    needs = set(meta.get('config_requires','').split(',')) & SECRETS
    if not (project_root(ROOT)/'speedtest/current').exists():
        needs.discard('SPEEDTEST_KEY')
    if not (project_root(ROOT)/'duplicati').exists():
        needs.discard('DUPLICATI_KEY')
    if name in ('delugevpn','qbittorrentvpn'):
        needs.add('MB_REGION')
    if name in ('gluetun','tailscale'):
        needs.update(network_tools.required(name,env,project_root(ROOT)))
    if name=='tdarr-node':
        needs.add('TDARR_ADMIN_PASS')
    module = (SOURCE/'modules'/(name+'.yml')).read_text()
    ports = re.findall(r"""^\s*-\s*['"]?(\$\{IP_ADDRESS\}|127\.0\.0\.1):(\d+):\d+(?:/(udp|tcp))?['"]?\s*$""",
                       module, re.M)
    published = [('local' if host=='127.0.0.1' else 'lan') +':'+str(moved or port)+'/'+(protocol or 'tcp')
                 for host,port,protocol in ports]
    for dep in companions:
        module += (SOURCE/'modules'/(dep+'.yml')).read_text()
    return dict(**row,published=published,flexible=name in advanced.FLEXIBLE,
                companions=[dict(id=s,name=APPS[s].get('display_name',APPS[s]['description'].split(' - ')[0])) for s in companions],
                category=meta.get('category','Other'),description=meta['description'],
                folderKeys=sorted(set(re.findall(r'\$\{([A-Z]+DIR)\}',module))),
                local=local,requires=sorted(k for k in needs if not env.get(k)),
                depends=[s for s in resolve([name],APPS)[1:] if s in PUBLIC],tip=first_run.setup_tip(name,env) if row['selected'] else '',
                risk=meta.get('risk',''),shareable=bool(name in SHAREABLE and url and not local))


def backups():
    parent = project_root(ROOT)/'backups'
    if not parent.is_dir() or parent.is_symlink():
        return []
    return [dict(id=p.name,automatic=p.name.startswith('auto-')) for p in
            sorted(parent.iterdir(),key=lambda p:p.name,reverse=True)
            if SNAPSHOT.fullmatch(p.name) and not p.is_symlink() and (p/'manifest.json').is_file()]


def state(household=False):
    issues = []
    try:
        old = project.current(APPS)
    except Exception:
        if household:
            return dict(installed=False,apps=[])
        old = None
        issues.append('Private settings or image lock unreadable. Check backups before continuing.')
    env = old.env if old else initial()
    settings = config(env)
    states = {}
    if old:
        try:
            states = status(env)
            engine.verify_mounts(old)
            if addresses().get(env['IP_ADDRESS']) != env['CIDR_ADDRESS'] or HOST != env['IP_ADDRESS']:
                issues.append('Network changed. Review and apply your server settings.')
        except (ValueError,OSError,RuntimeError) as err:
            issues.append(str(err))
    if household:
        return dict(installed=bool(old), apps=[application(s,env,states,True) for s in settings['services']
                    if s in SHAREABLE and s in settings['shared'] and application(s,env,states)['shareable']])
    with journal:
        history = [dict(j) for j in jobs]
    disk = shutil.disk_usage(project_root(ROOT))
    try:
        drives = volumes.drives()
    except (ValueError,OSError) as err:
        issues.append(str(err))
        drives = []
    legacy_info = dict(targets=[],manual=[],issue='')
    if LEGACY and not old:
        try:
            info = recovery.inspect_legacy(Path(LEGACY))
            prior = read_env(info['env'],legacy=True)
            required = {n:sorted(k for k in APPS[n].get('config_requires','').split(',')
                        if k in SECRETS and not prior.get(k)) for n in info['targets'] if n in APPS}
            if 'speedtest' in required and not (Path(LEGACY)/'speedtest/current').exists():
                required['speedtest']=[]
            if 'tdarr-node' in required and not prior.get('TDARR_ADMIN_PASS'):
                required['tdarr-node']=['TDARR_ADMIN_PASS']
            legacy_info.update(targets=info['targets'],manual=info['manual'],requires=required,
                               issue='Stop the original project before importing.' if info['running'] else '')
        except (OSError,ValueError,RuntimeError) as err:
            legacy_info['issue'] = str(err)
    root = project_root(ROOT)
    apps = [application(s,env,states) for s in PUBLIC]
    policy = backup_tools.status(root)
    manager = manager_upgrade.describe()
    images = guidance.updates(root, settings['services'])
    latest = next((j for j in history if j.get('stack')==stacks.selected()), None)
    return dict(apps=apps, setup=guidance.tasks(root,settings['services']),manager=manager,
                backupPolicy=policy, updates=images,
                alerts=guidance.notices(apps,stopped(),disk,policy,images,latest,manager),
                installed=bool(old), legacyInfo=legacy_info, host=HOST, project=env['COMPOSE_PROJECT_NAME'],
                disks=sorted(advanced.devices()),monitored=advanced.disk_names(env),
                privateApps=env.get('TS_APPS','').split(',') if env.get('TS_APPS') else [],
                remotePorts={s:p[1] for s,p in network_tools.TARGETS.items()},
                vpnProvider=env.get('GLUETUN_PROVIDER',''),config=settings,issues=issues,exclusive=EXCLUSIVE,
                drives=drives,gpus=hardware.available(),backups=backups(),jobs=history,
                legacy=[LEGACY] if LEGACY else [],version=os.getenv('MB_VERSION','development'),
                jellyfinNew=bool(old and 'jellyfin' in old.ids and env.get('JELLYFIN_NEW')=='1'),
                space=dict(total=disk.total,free=disk.free))


def signature():
    digest = hashlib.sha256()
    for name in recovery.CONTROLS:
        p = project_root(ROOT)/name
        require(not p.is_symlink(),'Linked control file.')
        if p.exists():
            digest.update(p.read_bytes())
    return digest.hexdigest()


def array(value, choices):
    require(isinstance(value,list) and all(isinstance(x,str) and x in choices for x in value)
            and len(set(value))==len(value),'Check the list of selected applications or libraries.')
    return value


def folder_access(model):
    """Expose only rendered bind paths and modes, never Compose environment values."""
    return [dict(app=app, source=v['source'], target=v['target'], readonly=bool(v.get('read_only')))
            for app, service in model.items() for v in service.get('volumes',[])
            if v.get('type')=='bind']


def review(body):
    old = project.current(APPS)
    before = old.ids if old else []
    env = dict(old.env) if old else initial()
    cfg = body.get('config')
    current = config(env)
    require(isinstance(cfg,dict) and set(cfg)==set(current), 'Reload the page and review the settings.')
    require(cfg['revision']==current['revision'],
            'Server settings changed since you opened this form. Reload the page and review your changes again.')
    origin = body.get('legacy','')
    warnings = []
    if origin:
        require(not old and LEGACY and origin==LEGACY,'Run the installer with --legacy and approve your storage paths first.')
        info = recovery.inspect_legacy(Path(origin))
        ids = resolve(project.legacy_env(info,env,APPS,selected=body.get('legacyServices')),APPS)
        omitted = [n for n in info['targets'] if n not in ids]+info['manual']
        if omitted:
            warnings.append('Left on the original server: '+', '.join(omitted)+'.')
        if 'duplicati' in ids:
            warnings.append('Review Duplicati backup sources and credentials before resuming scheduled jobs.')
        if 'speedtest' in ids:
            warnings.append('Speedtest uses a separate data folder. Keep the original history.')
        if 'tdarr-node' in ids:
            warnings.append('Check Tdarr node credentials after the import.')
        warnings.append('Copies stopped application data. Media stays in place. MinIO objects require separate export. Check all paths.')
    else:
        selected = array(cfg['services'],PUBLIC)
        collection = body.get('collection','custom')
        require(collection in ('custom','monitoring','essential','standard','family','live',
                               'cloud','books','office','organizer','protection','health','private','photos','documents','network'),
                'Choose an application collection.')
        if collection in ('essential','standard','family','live') or volumes.PLAYERS.intersection(before):
            require(volumes.PLAYERS.intersection(selected),
                    'Choose Plex, Jellyfin or Emby. Add a replacement before removing the last media server.')
        ids = resolve(selected,APPS)
        require(isinstance(cfg['paths'],dict) and set(cfg['paths'])==set(PATHS)
                and all(isinstance(x,str) and x.isprintable() for x in cfg['paths'].values()),
                'Choose absolute media directories.')
        env.update(cfg['paths'])
        env['PMSTAG'] = cfg['channel']
    require(type(cfg['keep']) is int and 0<=cfg['keep']<=100, 'Keep 0 through 100 automatic backups.')
    require(cfg['gpu'] in hardware.MODES, 'Unknown encoder.')
    shared = [s for s in array(cfg['shared'],PUBLIC) if s in ids and s in SHAREABLE]
    env['MB_SHARED'] = json.dumps(shared)
    env['MB_STORAGE'] = json.dumps({k:cfg[k] for k in STORAGE},sort_keys=True)
    env['BACKUP_KEEP'] = str(cfg['keep'])
    if 'jellyfin' in ids and 'jellyfin' not in before:
        env['JELLYFIN_NEW'] = '1' if not origin and not (project_root(ROOT)/'jellyfin').exists() else '0'
    credentials = body.get('secrets',{})
    require(isinstance(credentials,dict) and set(credentials)<=SECRETS,'Unknown application credentials.')
    for key,value in credentials.items():
        require(isinstance(value,str) and len(value)<=1024 and (not value or value.isprintable()),
                'Check the application credentials.')
        if key in ADMIN_KEYS:
            require(not env.get(key) or env[key]==value, 'Change an existing password inside the application.')
        if value or key in ('MB_DISKS','TS_APPS'):
            env[key] = value
    lan = addresses()
    require(HOST in lan, 'LAN address missing. Rerun install.sh with --ip.')
    env.update(IP_ADDRESS=HOST,CIDR_ADDRESS=lan[HOST],MEDIABOX_SERVICES=' '.join(ids))
    if not origin:
        for name in set(ids) & set(hardware.PLAYERS):
            env[name.upper()+'_GPU'] = cfg['gpu']
    project.finish_config(env,ids,APPS,project_root(ROOT),'import' if origin else 'settings' if old else 'install')
    requested = array(body.get('update',[]),set(before)&set(ids)&PUBLIC.keys())
    refresh = [s for s in ids if s in requested or APPS[s].get('internal') in requested]
    advanced.allocate(env,ids,before,warnings)
    if 'scrutiny' in ids:
        names = advanced.disk_names(env)
        if names:
            warnings.append('Disk monitoring grants raw read access to '+', '.join(names)+'.')
            if any(d.startswith('nvme') for d in names):
                warnings.append('NVMe monitoring also grants the collector the powerful SYS_ADMIN capability.')
        else:
            warnings.append('Scrutiny has no disks selected. Add a disk in Settings to start monitoring.')
    if 'tailscale' in ids:
        warnings.append('Private HTTPS access through Tailscale for '+env['TS_APPS']+'. Check your tailnet access rules.')
    budget = advanced.resources(ids,APPS,project_root(ROOT),warnings)
    budget.update(guidance.readiness(env,ids,warnings))
    saved = json.loads((project_root(ROOT)/'.mounts.json').read_text()) if old else None
    mounts = mount_ids(env,saved)
    move = body.get('replaceLocation')
    if move is not None:
        roots = json.loads(os.environ.get('MB_ROOTS','[]'))
        require(old and isinstance(move,dict) and move.get('from') in roots and move.get('to') in roots
                and move['from']!=move['to'], 'Choose two different approved storage locations.')
        source,target = Path(move['from']),Path(move['to'])
        require(move.get('verified') is True and not manager_upgrade.overlaps(source,target),
                'Verify your copies and choose two separate locations.')
        affected = {Path(p):target/Path(p).relative_to(source) for p in saved if Path(p).is_relative_to(source)}
        require(affected and all(str(p) not in mounts and str(q) in mounts and q.is_dir() and
                not p.samefile(q) and (not any(p.iterdir()) or any(q.iterdir()))
                for p,q in affected.items()), 'Copy and verify all destination folders before replacing this location.')
        warnings.append('Switch storage from '+move['from']+' to '+move['to']+'. Original files stay in place.')
    candidate = engine.Stack(env,APPS)
    engine.check_project(env,new=not old)
    model = candidate.model()
    advanced.compatibility(model,APPS,project_root(ROOT))
    previous = old.model() if old else {}
    engine.check_ports(model,previous)
    if old:
        engine.verify_mounts(old)
    warnings += volumes.warnings(env)
    ports = [f"{s}  {p['host_ip']}:{p['published']}/{p.get('protocol','tcp')}"
             for s,svc in model.items() for p in svc.get('ports',[])]
    added = [s for s in ids if s not in before]
    removed = [s for s in before if s not in ids]
    metadata = bool(old and not refresh and
        all(old.env.get(k)==env.get(k) for k in (env.keys() | old.env.keys())-{'MB_SHARED','BACKUP_KEEP'}))
    changed = [s for s in ids if s in before and (s in refresh or
        any(model[s].get(k)!=previous[s].get(k) for k in model[s] if k!='image')
        or (s=='plex' and old.env['PMSTAG']!=env['PMSTAG']))]
    if removed:
        warnings.append('Removed apps keep their settings and data. Media files are never moved.')
    access = folder_access(model)
    docker_apps = {v['app'] for v in access if v['source'].endswith('/docker.sock')}
    for s in added:
        if s in docker_apps:
            warnings.append(s+' can control this server through the Docker socket. Only install it if you trust it.')
        if s in ('mealie','calibre-web-automated'):
            warnings.append(APPS[s]['display_name']+' opens only on the server. Change its default sign-in before adding data.')
        elif APPS[s].get('risk') and s not in docker_apps:
            warnings.append(s+' has additional privileges or legacy software. Review its access before installing.')
        if (project_root(ROOT)/s).is_dir():
            warnings.append(s+' will reuse retained data.')
    incremental = engine.independent_additions(old,candidate,APPS,model,refresh)
    same = bool(old and env==old.env and not refresh)
    link = bool(not old and not origin and guidance.can_link(ids) and body.get('autoConnect') is True
                and not any((project_root(ROOT)/s).exists() for s in ids))
    if not same:
        token = secrets.token_urlsafe(24)
        remember(token,dict(stack=stacks.selected(),env=env,legacyRevision=info['fingerprint'] if origin else '',signature=signature(),expires=time.monotonic()+600,
                            origin=origin,refresh=refresh,mounts=mounts,metadata=metadata,autoConnect=link,move=move))
    used = volumes.used(env,ids)
    paths = {k:env[k] for k in PATHS if k in used}
    for key,folders in cfg['extra'].items():
        for index,folder in enumerate(folders,2):
            if folder in mounts:
                paths[f'{PATHS[key].title()} · {index}'] = folder
    return dict(id='' if same else token,add=added,remove=removed,change=changed,services=ids,
                paths=paths,ports=ports,access=access,resources=budget,autoConnect=link,
                companions=[s for s in ids if s not in PUBLIC],updates=requested,
                plexChannel=env['PMSTAG'] if 'plex' in ids else '',
                unchanged=same,warnings=warnings,summary='No changes needed.' if same else
                'Save settings without restarting applications.' if metadata else
                'Start the new apps without stopping your existing services.' if incremental else
                'Verify a local backup and restart this stack if needed.' if old else
                'Install the selected applications and verify that they start.')


STOPPED = PRIVATE/'stopped.json'


def pause_file():
    return STOPPED if stacks.selected()==stacks.DEFAULT else project_root(ROOT)/'.stopped.json'


def stopped():
    path = pause_file()
    return set(json.loads(path.read_text())) if path.is_file() else set()


def save_pause(names):
    atomic(pause_file(),json.dumps(sorted(names)))


def validate_host(old):
    engine.verify_mounts(old)
    require(HOST==old.env['IP_ADDRESS'] and addresses().get(HOST)==old.env['CIDR_ADDRESS'],
            'Network changed. Review settings before starting.')
    engine.check_hardware(old.env,old.ids)


def apply(plan):
    require(signature()==plan['signature'] and time.monotonic()<plan['expires'],
            'Settings changed or preview expired. Review again.')
    old = project.current(APPS)
    if old:
        engine.verify_mounts(old)
    if plan.get('origin'):
        current = recovery.inspect_legacy(Path(plan['origin']))
        require(not current['running'] and current['fingerprint']==plan['legacyRevision'],
                'Legacy project changed since the preview. Review it again.')
    env = plan['env']
    if plan['metadata']:
        atomic(project_root(ROOT)/'.env',encode(env))
        print('Preferences saved. All applications left running.')
        return
    require(addresses().get(HOST)==env['CIDR_ADDRESS'],'Network changed since preview.')
    if plan.get('move'):
        require(all(Path(p).is_dir() for p in plan['mounts']), 'Check the copied folders before switching storage.')
    engine.deploy(env,APPS,old,origin=plan['origin'],planned=plan['mounts'],refresh=plan['refresh'],
                  legacy_revision=plan.get('legacyRevision'))
    backup_tools.revoke_removed(old,env)
    paused = stopped() & set(env['MEDIABOX_SERVICES'].split())
    if paused:
        project.current(APPS).call('stop',*sorted(paused))
    save_pause(paused)
    if plan.get('autoConnect') and not old and not plan['origin']:
        try:
            guidance.connect(project_root(ROOT),config(env)['services'],env,apply=True,automatic=True)
        except Exception:
            print('Review connections in the setup checklist. Your apps are installed.')


def setup_player(old, body):
    require('jellyfin' in old.ids and old.env.get('JELLYFIN_NEW')=='1',
            'Use Jellyfin to manage an existing server.')
    require(old.call('port','jellyfin','8096',capture=True).strip()==f'{HOST}:8096',
            'Check the managed Jellyfin port before setup.')
    api = first_run.Jellyfin(HOST)
    cfg = config(old.env)
    keys = {'tv':'TVDIR','movies':'MOVIEDIR','music':'MUSICDIR'}
    libraries = array(body.get('libraries',[]),[k for k,v in keys.items() if v in cfg['enabledPaths']])
    username,password = body.get('username'),body.get('password')
    require(isinstance(username,str) and 0<len(username)<=128 and isinstance(password,str)
            and 12<=len(password)<=256, 'Use an account name and a 12 to 256 character password.')
    if not api.ready():
        api.create(username,password,libraries,body.get('localOnly') is True,
                   {k:len(cfg['extra'].get(v,[])) for k,v in keys.items()})
    else:
        print('Already configured. Sign in to Jellyfin to manage libraries.')
    atomic(project_root(ROOT)/'.env',encode(dict(old.env,JELLYFIN_NEW='0')))


def restore(body):
    item = body.get('snapshot')
    require(any(b['id']==item for b in backups()),'Choose a local snapshot from the list.')
    path = project_root(ROOT)/'backups'/item
    data = path/'data'
    meta = recovery.snapshot_meta(path)
    require(meta['project']==stacks.selected(),'Wrong backup project.')
    env = read_env(data/'.env')
    require('MB_STORAGE' in env and env['IP_ADDRESS']==HOST,'Check the server address and backup source.')
    engine.check_project(env)
    try:
        old = project.current(APPS)
    except (ValueError,KeyError,OSError):
        old = None
    if not old:
        require(not engine.run(['docker','ps','-aq','--filter',
                'label=com.docker.compose.project='+stacks.selected()],capture=True).strip(),
                'Control files incomplete. Preserve application data and remove stale media containers before recovery.')
    project.restore(path,APPS,old)
    backup_tools.revoke_removed(old,env)
    save_pause([])


def action(body):
    op = body['action']
    if op=='restore':
        return restore(body)
    if op=='recover':
        backup_tools.recover(body,APPS,initial())
        save_pause([])
        return
    if op=='scheduled-backup':
        return backup_tools.scheduled(APPS)
    old = project.current(APPS)
    require(old,'Install or import a server first.')
    engine.check_project(old.env)
    if op=='backup-policy':
        return backup_tools.configure(old,body)
    if op=='setup-task':
        return guidance.record(project_root(ROOT),config(old.env)['services'],body.get('task'),body.get('done'))
    if op=='scan-updates':
        return guidance.scan(old,APPS)
    app = body.get('app')
    require(not app or (app in old.ids and app in PUBLIC), 'Choose an installed application.')
    names = [app,*children(app,APPS)] if app else old.ids
    if op=='stop':
        old.call('stop',*names)
        save_pause(stopped() | set(names))
        print('Stopped '+', '.join(names))
        return
    if op=='logs':
        # Show only bounded recent messages in the authenticated session.
        print(old.call('logs','--no-color','--tail','60',*names,capture=True)[-16000:])
        return
    if op=='backups':
        recovery.report(project_root(ROOT),old.ids)
        return
    if op=='backup':
        return backup_tools.take(old)
    validate_host(old)
    if op in ('start','restart','resume'):
        if op=='resume':
            current = status(old.env)
            names = [s for s in names if s not in stopped() and current.get(s,('missing',))[0]!='running']
            if not names:
                return
        if op=='restart' and any(s not in PUBLIC for s in names):
            old.call('stop',*names)
            old.call('up','-d','--wait','--wait-timeout','180',*names)
        elif op=='restart':
            old.call('restart',*names)
            old.wait_started(names)
        else:
            old.call('up','-d','--wait','--wait-timeout','180',*names)
        save_pause(stopped()-set(resolve(names,APPS)))
        print('Started '+', '.join(names))
    elif op=='plex-claim':
        plex.claim(old,body)
    elif op=='jellyfin':
        setup_player(old,body)
    elif op=='storage-check':
        volumes.prepare(old.model(),old.env)
        print('Storage identities, access and selected import checks passed.')
    elif op=='benchmark':
        benchmark.collect(old,APPS,3)
    elif op=='gpu-test':
        hardware.check(old)
    elif op=='vpn-check':
        require(set(names)&set(vpncheck.CLIENTS),'Select an installed VPN client.')
        vpncheck.check(old,[app] if app else ())
    elif op in ('connect','probe','doctor'):
        if op=='doctor':
            old.model()
            running = set(old.call('ps','--status','running','--services',capture=True).split())
            require(set(old.ids)<=running,'Check stopped applications: '+', '.join(sorted(set(old.ids)-running)))
            print('Host network, Docker project, settings, devices, mounts and services checked.')
        env = dict(old.env)
        client = body.get('clientId')
        if client:
            require(op=='connect' and client in old.ids and client in integrations._CLIENTS,
                    'Choose an installed download client.')
            env.update(CLIENT_ID=client,CLIENT_USER=body.get('clientUsername',''),
                       CLIENT_PASS=body.get('clientPassword',''))
        guidance.connect(project_root(ROOT),config(old.env)['services'],env,apply=op=='connect')


def public_output(value, sensitive):
    for string in sensitive:
        if isinstance(string,str) and string:
            value = value.replace(string,'[hidden]')
    value = re.sub(r'(?i)^.*(?:password|passphrase|api.?key|token|authorization|cookie|secret|bearer|claim-[a-z0-9_-]{12,}|credentials|://[^/ ]+@).*',
                   '[private line omitted]',value,flags=re.M)
    return value[-16000:]


def persist():
    # All detailed output, including logs and user-supplied identifiers, is memory only.
    atomic(PRIVATE/'jobs.json',json.dumps([dict(j,output='',message=j['status'].capitalize()) for j in jobs]))


def remember(token, plan):
    for key in list(plans):
        if plans[key]['expires']<=time.monotonic() or plans[key]['stack']==plan['stack']:
            del plans[key]
    require(len(plans)<16,'Too many pending reviews. Wait for an older review to expire.')
    plans[token]=plan


def run_catalog(op,payload,sensitive):
    with stacks.scope(payload.get('stack',stacks.DEFAULT)), project.locked():
        env = payload.get('env',{}) if op=='apply' else {}
        if (project_root(ROOT)/'.env').is_file() and op not in ('restore','scheduled-backup'):
            env = dict(read_env(project_root(ROOT)/'.env'),**env)
            require(env['COMPOSE_PROJECT_NAME']==stacks.selected(),'Wrong catalog project.')
        sensitive.extend(env.get(k) for k in (SECRETS | GENERATED))
        if op=='apply':
            apply(payload)
        else:
            action(payload)


def execute(job, op, payload):
    with journal:
        job.update(status='running',message='Running')
    stream = io.StringIO()
    sensitive = [payload.get('password'),payload.get('clientPassword'),payload.get('claimCode')]
    try:
        with manager_upgrade.activity(op), contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
            if payload.get('kind')=='compose':
                if op=='apply':
                    compose.apply(payload)
                else:
                    compose.action(payload,sensitive)
            elif op in ('manager-update','manager-rollback'):
                manager_upgrade.start(op)
            elif op=='retire-storage':
                manager_upgrade.retire(payload.get('path'))
            elif op=='resume':
                failures = []
                for name in stacks.catalogs():
                    try:
                        run_catalog(op,dict(stack=name,action=op),sensitive)
                    except Exception as err:
                        failures.append(name+': '+str(err))
                require(not failures,' | '.join(failures))
            else:
                run_catalog(op,payload,sensitive)
        result = 'success'
        message = ('Request sent. Sign back in and check the manager status.'
                   if op in ('manager-update','manager-rollback','retire-storage') else 'Complete')
    except Exception as err:
        result = 'failed'
        message = str(err) if isinstance(err,(ValueError,OSError,RuntimeError)) else (
            'Could not complete the operation. Check the settings, storage and worker logs.')
        if not isinstance(err,(ValueError,OSError,RuntimeError)):
            print('Worker error type:',type(err).__name__,flush=True)
    finally:
        with journal:
            job.update(status=result,message=public_output(message,sensitive),
                       output=public_output(stream.getvalue(),sensitive))
            try:
                persist()
            finally:
                last_view.clear()
                busy.clear()


def submit(op,payload):
    require(not busy.is_set(),'Wait for the current task to finish.')
    if op not in ('resume','scheduled-backup') and payload.get('kind')!='compose':
        with stacks.scope(payload.get('stack',stacks.DEFAULT)):
            if cache_key('admin') not in last_view:
                last_view[cache_key('admin')] = state()
    job = dict(id=secrets.token_hex(12),stack=payload.get('stack',stacks.DEFAULT),action=op,status='queued',message='Waiting',output='',
               started=datetime.datetime.now(datetime.timezone.utc).isoformat())
    with journal:
        jobs.insert(0,job)
        del jobs[16:]
        persist()
        busy.set()
    threading.Thread(target=execute,args=(job,op,payload),daemon=False).start()
    return dict(id=job['id'])


def cache_key(role):
    return role if stacks.selected()==stacks.DEFAULT else (role,stacks.selected())


def view(role):
    # While a job is replacing settings or containers, return the most recent
    # consistent view plus live job status. Do not poll Docker during every refresh.
    with gate:
        key = cache_key(role)
        with journal:
            if busy.is_set() and key in last_view:
                if role=='household':
                    return last_view[key]
                return dict(last_view[key],jobs=[dict(j) for j in jobs])
        result = state(role=='household')
        if result.get('installed'):
            last_view[key] = result
        return result


def dispatch(method,url,role,body):
    require(role in ('admin','household'),'Sign in to continue.')
    route = urlsplit(url)
    query = parse_qs(route.query)
    if method=='GET' and route.path=='/api/state':
        if role=='household':
            require(not query,'Household access is limited to shared applications.')
            result = view(role)
            for name in stacks.catalogs():
                if name != stacks.DEFAULT:
                    with stacks.scope(name):
                        extra = view(role)
                        result = dict(installed=result['installed'] or extra['installed'],
                                      apps=result['apps']+extra['apps'])
            return result
        name = stacks.validate(query.get('stack',[stacks.DEFAULT])[0])
        require(not compose.record(name) or 'stack' not in query,'Open this project in Stacks.')
        if name==stacks.DEFAULT:
            return view(role)
        with stacks.scope(name):
            return view(role)
    require(role=='admin','Administrator required.')
    if method=='GET' and route.path in ('/api/recovery','/api/diagnostics','/api/plex'):
        name = stacks.validate(query.get('stack',[stacks.DEFAULT])[0])
        require(not compose.record(name),'Choose a catalog stack.')
        with stacks.scope(name):
            if route.path=='/api/diagnostics':
                return guidance.diagnostics(view(role))
            with gate:
                require(not busy.is_set(),'Wait for the current task to finish.')
                if route.path=='/api/plex':
                    with project.locked():
                        return plex.status(project.current(APPS))
                return backup_tools.inspect(project_root(ROOT),query.get('snapshot',[''])[0])
    if method=='GET' and route.path=='/api/releases':
        args = parse_qs(route.query, keep_blank_values=True, strict_parsing=True, max_num_fields=1)
        require(set(args)=={'apps'},'Choose catalog applications.')
        names = args['apps'][0].split(',')
        require(len(names)<=len(APPS) and len(set(names))==len(names) and
                all(n in APPS and n in releases.SOURCES for n in names),'Choose distinct catalog applications.')
        return dict(apps=releases.statuses(names))
    if method=='GET' and route.path=='/api/stacks':
        disk = shutil.disk_usage(ROOT)
        with journal:
            history = [dict(j) for j in jobs]
        return dict(**compose.overview(),manager=manager_upgrade.describe(),jobs=history,host=HOST,legacy=[LEGACY] if LEGACY else [],
                    space=dict(total=disk.total,free=disk.free))
    if method=='GET' and route.path=='/api/regions':
        names = json.loads(engine.run([sys.executable,str(SOURCE/'ovpn/check.py'),'--regions'],capture=True))
        return dict(regions=names)
    if method=='GET' and route.path=='/api/browse':
        with stacks.scope(query.get('stack',[stacks.DEFAULT])[0]):
            return volumes.browse(query.get('path',[''])[0])
    require(method=='POST' and type(body) is dict,'Unsupported operation.')
    with gate:
        require(not busy.is_set(),'Wait for the current task to finish.')
        if route.path=='/api/apply':
            item = plans.pop(body.get('id'),None)
            require(item and item['expires']>time.monotonic(),'Review a fresh plan before applying.')
            if item.get('autoConnect') and body.get('autoConnect') is not True:
                item['autoConnect'] = False
            return submit('apply',item)
        name = stacks.validate(body.get('stack',stacks.DEFAULT))
        custom = body.get('kind')=='compose'
        require(custom or not compose.record(name),'This name belongs to a Compose project.')
        if route.path=='/api/plan':
            if custom:
                reply,item = compose.review(body)
                token = secrets.token_urlsafe(24)
                remember(token,dict(**item,expires=time.monotonic()+600))
                return dict(**reply,id=token)
            if name==stacks.DEFAULT:
                return review(body)
            with stacks.scope(name):
                return review(body)
        require(route.path=='/api/action' and body.get('action') in (compose.ACTIONS if custom else ACTIONS),
                'Unknown action.')
        for token in list(plans):
            if plans[token]['stack']==name:
                del plans[token]
        return submit(body['action'],body)


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_GET(self):
        try:
            count = int(self.headers.get('Content-Length','0'))
            require(0<=count<=65536,'Request too large.')
            data = json.loads(self.rfile.read(count)) if count else {}
            reply = dispatch(self.command,self.path,self.headers.get('X-Mediabox-Role'),data)
            code = 200
        except (ValueError,RuntimeError,OSError) as err:
            reply,code = {'error':str(err)},400
        except (KeyError,TypeError,AttributeError) as err:
            import traceback
            frame = traceback.extract_tb(err.__traceback__)[-1]
            print('Bad request',type(err).__name__,Path(frame.filename).name,frame.lineno,flush=True)
            reply,code = {'error':'Check settings and try again.'},400
        except Exception as err:
            print('Request error type:',type(err).__name__,flush=True)
            reply,code = {'error':'Check Docker and worker configuration.'},500
        raw = json.dumps(reply).encode()
        self.send_response(code)
        self.send_header('Content-Type','application/json')
        self.send_header('Content-Length',str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    do_POST = do_GET


def serve():
    os.umask(0o077)
    engine.local_docker()
    if (PRIVATE/'jobs.json').exists():
        jobs.extend(json.loads((PRIVATE/'jobs.json').read_text())[:16])
        for job in jobs:
            if job['status'] in ('running','queued'):
                job.update(status='failed',message='Worker restarted. Check the server before retrying.')
    SOCKET.unlink(missing_ok=True)
    with socketserver.ThreadingUnixStreamServer(str(SOCKET),Handler) as server:
        SOCKET.chmod(0o600)
        if stacks.catalogs():
            submit('resume',{'action':'resume'})
        threading.Thread(target=backup_tools.scheduler,args=(gate,busy,submit),daemon=True).start()
        signal.signal(signal.SIGTERM,lambda *_:threading.Thread(target=server.shutdown).start())
        server.serve_forever()


if __name__=='__main__':
    serve()
