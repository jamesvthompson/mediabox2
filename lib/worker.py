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

import benchmark
import engine
import first_run
import hardware
import integrations
import project
import recovery
import volumes
import vpncheck
from settings import (ROOT, SOURCE, PATHS, addresses, atomic, catalog, defaults,
                      encode, mount_ids, read_env, require, resolve)

HOST = os.environ.get('MB_HOST','')
LEGACY = os.environ.get('MB_LEGACY','')
PRIVATE = Path('/state')
APPS = catalog()
SECRETS = {'PIAUNAME','PIAPASS','SQLITE_PASS','MINIO_PASS','DUPLICATI_PASS',
           'DUPLICATI_KEY','SPEEDTEST_KEY','TDARR_ADMIN_PASS','TDARR_API_KEY','MB_REGION'}
SHAREABLE = {'jellyfin','plex','emby','audiobookshelf','navidrome','calibre-web',
             'seerr','overseerr','kavita','komga','jellyseerr','ombi'}
STORAGE = ('enabledPaths','extra','optimized','members')
ACTIONS = {'start','stop','restart','logs','doctor','benchmark','backup','backups',
           'restore','gpu-test','vpn-check','connect','jellyfin','probe','storage-check'}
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
    env = defaults(ROOT,HOST,lan[HOST])
    env.update(COMPOSE_PROJECT_NAME='mediabox-media', BACKUP_KEEP='3',
               DOCKERGRP=os.environ.get('MB_GID',env['DOCKERGRP']),
               HOSTNAME=os.environ.get('MB_MACHINE',env['HOSTNAME']))
    return env


def config(env):
    data = dict(enabledPaths=['MOVIEDIR','TVDIR','MUSICDIR','MISCDIR'],
                extra={},optimized=False,members={})
    data.update(json.loads(env.get('MB_STORAGE','{}')))
    ids = env.get('MEDIABOX_SERVICES','').split()
    revision = hashlib.blake2s(json.dumps(env,sort_keys=True).encode(),key=REVISION_KEY).hexdigest()
    return dict(revision=revision,services=ids, paths={k:env[k] for k in PATHS}, keep=recovery.keep_count(env),
                gpu=next((hardware.mode(env,s) for s in ids if s in hardware.PLAYERS),'none'),
                channel=env['PMSTAG'], shared=json.loads(env.get('MB_SHARED','[]')),**data)


def status(env):
    rows = engine.run(['docker','ps','-a','--filter',
        'label=com.docker.compose.project='+env['COMPOSE_PROJECT_NAME'],
        '--filter','label=com.docker.compose.project.working_dir='+str(ROOT),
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
    url = meta.get('homer_url','')
    local = False
    if url.startswith(('http://locip:', 'https://locip:')):
        url = url.replace('locip',env['IP_ADDRESS'])
    elif name in ('homer','dashy'):
        url = 'http://'+env['IP_ADDRESS']+'/'
    else:
        local = bool(meta.get('port'))
        scheme = 'https' if name in ('sqlitebrowser','portainer') else 'http'
        suffix = '/filebrowser/' if name=='filebrowser' else '/'
        url = scheme+'://127.0.0.1:'+meta['port']+suffix if local else ''
    status_, health = states.get(name,('missing',''))
    icon = Path(meta.get('homer_icon','')).name
    row = dict(id=name,name=meta.get('homer_name') or meta['description'].split(' - ')[0],
               selected=name in env.get('MEDIABOX_SERVICES','').split(),url=url,
               icon=icon if icon and (SOURCE/'homer_assets/icons'/icon).is_file() else '',
               status=status_,health=health)
    if household:
        return row
    needs = set(meta.get('config_requires','').split(',')) & SECRETS
    if not (ROOT/'speedtest/current').exists():
        needs.discard('SPEEDTEST_KEY')
    if not (ROOT/'duplicati').exists():
        needs.discard('DUPLICATI_KEY')
    if name in ('delugevpn','qbittorrentvpn'):
        needs.add('MB_REGION')
    if name=='tdarr-node':
        needs.add('TDARR_ADMIN_PASS')
    return dict(**row,category=meta.get('category','Other'),description=meta['description'],
                local=local,requires=sorted(k for k in needs if not env.get(k)),
                depends=resolve([name],APPS)[1:],tip=first_run.setup_tip(name,env) if row['selected'] else '',
                risk=meta.get('risk',''),shareable=bool(name in SHAREABLE and url and not local))


def backups():
    parent = ROOT/'backups'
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
    disk = shutil.disk_usage(ROOT)
    try:
        drives = volumes.drives()
    except (ValueError,OSError) as err:
        issues.append(str(err))
        drives = []
    return dict(installed=bool(old), host=HOST, project=env['COMPOSE_PROJECT_NAME'],
                apps=[application(s,env,states) for s in APPS],config=settings,issues=issues,
                drives=drives,gpus=hardware.available(),backups=backups(),jobs=history,
                legacy=[LEGACY] if LEGACY else [],version=os.getenv('MB_VERSION','development'),
                jellyfinNew=bool(old and 'jellyfin' in old.ids and env.get('JELLYFIN_NEW')=='1'),
                space=dict(total=disk.total,free=disk.free))


def signature():
    digest = hashlib.sha256()
    for name in recovery.CONTROLS:
        p = ROOT/name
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
        ids = resolve(project.legacy_env(info,env,APPS),APPS)
        warnings.append('Copies stopped application data. Media stays in place. MinIO objects require separate export. Check all paths.')
    else:
        ids = resolve(array(cfg['services'],APPS),APPS)
        require(isinstance(cfg['paths'],dict) and set(cfg['paths'])==set(PATHS)
                and all(isinstance(x,str) and x.isprintable() for x in cfg['paths'].values()),
                'Choose absolute media directories.')
        env.update(cfg['paths'])
        env['PMSTAG'] = cfg['channel']
    require(type(cfg['keep']) is int and 0<=cfg['keep']<=100, 'Keep 0 through 100 automatic backups.')
    require(cfg['gpu'] in hardware.MODES, 'Unknown encoder.')
    shared = [s for s in array(cfg['shared'],APPS) if s in ids and s in SHAREABLE]
    env['MB_SHARED'] = json.dumps(shared)
    env['MB_STORAGE'] = json.dumps({k:cfg[k] for k in STORAGE},sort_keys=True)
    env['BACKUP_KEEP'] = str(cfg['keep'])
    if 'jellyfin' in ids and 'jellyfin' not in before:
        env['JELLYFIN_NEW'] = '1' if not origin and not (ROOT/'jellyfin').exists() else '0'
    credentials = body.get('secrets',{})
    require(isinstance(credentials,dict) and set(credentials)<=SECRETS,'Unknown application credentials.')
    for key,value in credentials.items():
        require(isinstance(value,str) and len(value)<=1024 and (not value or value.isprintable()),
                'Check the application credentials.')
        if value:
            env[key] = value
    lan = addresses()
    require(HOST in lan, 'LAN address missing. Rerun install.sh with --ip.')
    env.update(IP_ADDRESS=HOST,CIDR_ADDRESS=lan[HOST],MEDIABOX_SERVICES=' '.join(ids))
    if not origin:
        for name in set(ids) & set(hardware.PLAYERS):
            env[name.upper()+'_GPU'] = cfg['gpu']
    project.finish_config(env,ids,APPS,ROOT,'import' if origin else 'settings' if old else 'install')
    refresh = array(body.get('update',[]),set(before)&set(ids))
    saved = json.loads((ROOT/'.mounts.json').read_text()) if old else None
    mounts = mount_ids(env,saved)
    candidate = engine.Stack(env,APPS)
    engine.check_project(env,new=not old)
    model = candidate.model()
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
        if APPS[s].get('risk') and s not in docker_apps:
            warnings.append(s+' has additional privileges or legacy software. Review its access before installing.')
        if (ROOT/s).is_dir():
            warnings.append(s+' will reuse retained data.')
    incremental = engine.independent_additions(old,candidate,APPS,model,refresh)
    same = bool(old and env==old.env and not refresh)
    if not same:
        token = secrets.token_urlsafe(24)
        plans.clear()
        plans[token] = dict(env=env,signature=signature(),expires=time.monotonic()+600,
                            origin=origin,refresh=refresh,mounts=mounts,metadata=metadata)
    used = volumes.used(env,ids)
    paths = {k:env[k] for k in PATHS if k in used}
    for key,folders in cfg['extra'].items():
        for index,folder in enumerate(folders,2):
            if folder in mounts:
                paths[f'{PATHS[key].title()} · {index}'] = folder
    return dict(id='' if same else token,add=added,remove=removed,change=changed,services=ids,
                paths=paths,ports=ports,access=access,
                unchanged=same,warnings=warnings,summary='No changes needed.' if same else
                'Save settings without restarting applications.' if metadata else
                'Start the new apps without stopping your existing services.' if incremental else
                'Verify a local backup and restart the media stack if needed.' if old else
                'Install the selected applications and verify that they start.')


STOPPED = PRIVATE/'stopped.json'


def stopped():
    return set(json.loads(STOPPED.read_text())) if STOPPED.is_file() else set()


def save_pause(names):
    atomic(STOPPED,json.dumps(sorted(names)))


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
    env = plan['env']
    if plan['metadata']:
        atomic(ROOT/'.env',encode(env))
        print('Preferences saved. All applications left running.')
        return
    require(addresses().get(HOST)==env['CIDR_ADDRESS'],'Network changed since preview.')
    engine.deploy(env,APPS,old,origin=plan['origin'],planned=plan['mounts'],refresh=plan['refresh'])
    paused = stopped() & set(env['MEDIABOX_SERVICES'].split())
    if paused:
        project.current(APPS).call('stop',*sorted(paused))
    save_pause(paused)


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
    atomic(ROOT/'.env',encode(dict(old.env,JELLYFIN_NEW='0')))


def restore(body):
    item = body.get('snapshot')
    require(any(b['id']==item for b in backups()),'Choose a local snapshot from the list.')
    path = ROOT/'backups'/item
    data = path/'data'
    meta = recovery.snapshot_meta(path)
    require(meta['project']=='mediabox-media','Wrong backup project.')
    env = read_env(data/'.env')
    require('MB_STORAGE' in env and env['IP_ADDRESS']==HOST,'Check the server address and backup source.')
    engine.check_project(env)
    try:
        old = project.current(APPS)
    except (ValueError,KeyError,OSError):
        old = None
    if not old:
        require(not engine.run(['docker','ps','-aq','--filter',
                'label=com.docker.compose.project=mediabox-media'],capture=True).strip(),
                'Control files incomplete. Preserve application data and remove stale media containers before recovery.')
    project.restore(path,APPS,old)
    save_pause([])


def action(body):
    op = body['action']
    if op=='restore':
        return restore(body)
    old = project.current(APPS)
    require(old,'Install or import a server first.')
    engine.check_project(old.env)
    app = body.get('app')
    require(not app or app in old.ids, 'Choose an installed application.')
    names = [app] if app else old.ids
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
        recovery.report(ROOT,old.ids)
        return
    if op=='backup':
        engine.verify_mounts(old)
        recovery.check_space(ROOT,old.ids)
        engine.snapshot(old)
        return
    validate_host(old)
    if op in ('start','restart','resume'):
        if op=='resume':
            current = status(old.env)
            names = [s for s in names if s not in stopped() and current.get(s,('missing',))[0]!='running']
            if not names:
                return
        if op=='restart':
            old.call('restart',*names)
            old.wait_started(names)
        else:
            old.call('up','-d','--wait','--wait-timeout','180',*names)
        save_pause(stopped()-set(resolve(names,APPS)))
        print('Started '+', '.join(names))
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
        for row in integrations.connect(ROOT,old.ids,env,apply=op=='connect'):
            print(row)


def public_output(value, sensitive):
    for string in sensitive:
        if isinstance(string,str) and string:
            value = value.replace(string,'[hidden]')
    value = re.sub(r'(?i)^.*(?:password|passphrase|api.?key|token|authorization|cookie|secret|bearer|credentials|://[^/ ]+@).*',
                   '[private line omitted]',value,flags=re.M)
    return value[-16000:]


def persist():
    # All detailed output, including logs and user-supplied identifiers, is memory only.
    atomic(PRIVATE/'jobs.json',json.dumps([dict(j,output='',message=j['status'].capitalize()) for j in jobs]))


def execute(job, op, payload):
    with journal:
        job.update(status='running',message='Running')
    stream = io.StringIO()
    sensitive = [payload.get('password'),payload.get('clientPassword')]
    try:
        with project.locked(), contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
            env = payload.get('env',{}) if op=='apply' else {}
            if (ROOT/'.env').is_file() and op!='restore':
                env = dict(read_env(ROOT/'.env'),**env)
            sensitive.extend(env.get(k) for k in SECRETS)
            if op=='apply':
                apply(payload)
            else:
                action(payload)
        result,message = 'success','Complete'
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
    if op!='resume' and 'admin' not in last_view:
        last_view['admin'] = state()
    job = dict(id=secrets.token_hex(12),action=op,status='queued',message='Waiting',output='',
               started=datetime.datetime.now(datetime.timezone.utc).isoformat())
    with journal:
        jobs.insert(0,job)
        del jobs[16:]
        persist()
        busy.set()
    threading.Thread(target=execute,args=(job,op,payload),daemon=False).start()
    return dict(id=job['id'])


def view(role):
    # While a job is replacing settings or containers, return the most recent
    # consistent view plus live job status. Do not poll Docker during every refresh.
    with gate:
        with journal:
            if busy.is_set() and role in last_view:
                if role=='household':
                    return last_view[role]
                return dict(last_view[role],jobs=[dict(j) for j in jobs])
        result = state(role=='household')
        last_view[role] = result
        return result


def dispatch(method,url,role,body):
    require(role in ('admin','household'),'Sign in to continue.')
    route = urlsplit(url)
    if method=='GET' and route.path=='/api/state':
        return view(role)
    require(role=='admin','Administrator required.')
    if method=='GET' and route.path=='/api/regions':
        names = json.loads(engine.run([sys.executable,str(SOURCE/'ovpn/check.py'),'--regions'],capture=True))
        return dict(regions=names)
    if method=='GET' and route.path=='/api/browse':
        return volumes.browse(parse_qs(route.query).get('path',[''])[0])
    require(method=='POST' and type(body) is dict,'Unsupported operation.')
    with gate:
        require(not busy.is_set(),'Wait for the current task to finish.')
        if route.path=='/api/plan':
            return review(body)
        if route.path=='/api/apply':
            item = plans.pop(body.get('id'),None)
            require(item and item['expires']>time.monotonic(),'Review a fresh plan before applying.')
            return submit('apply',item)
        require(route.path=='/api/action' and body.get('action') in ACTIONS,'Unknown action.')
        plans.clear()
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
        if (ROOT/'.env').exists():
            submit('resume',{'action':'resume'})
        signal.signal(signal.SIGTERM,lambda *_:threading.Thread(target=server.shutdown).start())
        server.serve_forever()


if __name__=='__main__':
    serve()
