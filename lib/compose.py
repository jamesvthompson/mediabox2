"""Manage trusted Compose projects without rewriting their source or restart policies."""
import datetime
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import subprocess

import engine
import stacks
from settings import ROOT, atomic, require

STORE = Path('/state/compose')
BACKUP = re.compile(r'\d{8}-\d{6}-[a-f0-9]{8}')
SERVICE = re.compile('[a-zA-Z0-9_][a-zA-Z0-9_.-]*')
OPERATIONS = {'deploy','register','update','restore'}
ACTIONS = {'start','stop','restart','logs','backup','forget'}


def location(name):
    return STORE/stacks.validate(name)


def record(name):
    file = location(name)/'project.json'
    return json.loads(file.read_text()) if file.is_file() else None


def encoded(data):
    return json.dumps(data,sort_keys=True,separators=(',',':'))


def revision(data):
    return hashlib.sha256(encoded(data).encode()).hexdigest()


def saved(name):
    return sorted((p.stem for p in location(name).glob('*.json') if BACKUP.fullmatch(p.stem)),reverse=True)


def index():
    return {p.parent.name:json.loads(p.read_text()) for p in STORE.glob('*/project.json')}


def overview():
    groups = stacks.inventory()
    items = [stacks.catalog_summary(n,p,groups) for n,p in stacks.catalogs().items()]
    registered = set()
    for name, item in sorted(index().items()):
        path = item['path']
        registered.add(path)
        issue = '' if Path(path) in stacks.approved() else 'Approve this directory again with --project.'
        items.append(stacks.summary(name,'compose',path,item['services'],groups,saved(name),issue))
    managed = {i['name'] for i in items}
    unmanaged = [dict(name=n,path=next(iter(row['paths'])) if len(row['paths'])==1 else '')
                 for n,row in sorted(groups.items()) if n not in managed]
    return dict(stacks=items,version=os.getenv('MB_VERSION','development'),available=list(stacks.suggestions(groups,registered)),unmanaged=unmanaged)


def validate_spec(spec):
    path = Path(spec['path'])
    require(path in stacks.approved() and path.is_dir() and path.resolve()==path,
            'Approve this trusted Compose directory with --project on the server.')
    files = spec['files']
    require(isinstance(files,list) and 0<len(files)<=16 and all(isinstance(f,str) for f in files)
            and len(set(files))==len(files),'Choose one or more distinct Compose files in merge order.')
    profiles = spec['profiles']
    require(isinstance(profiles,list) and len(profiles)<=32 and all(isinstance(v,str)
            and (v=='*' or SERVICE.fullmatch(v)) for v in profiles),'Check the selected Compose profiles.')
    require(isinstance(spec['envFile'],str),'Check the environment filename.')
    for filename in [*files, spec['envFile'] or '.env']:
        if filename=='.env' and not spec['envFile'] and filename not in files and not (path/filename).exists():
            continue
        source = path/filename
        require(filename and filename.isprintable() and not Path(filename).is_absolute()
                and '..' not in Path(filename).parts and source.resolve()==source and source.is_file(),
                'Select existing, regular files inside the approved directory. Links are disabled.')
    return path


def call(name, spec, args, frozen=None):
    path = validate_spec(spec) if frozen is None else Path(spec['path'])
    require(path in stacks.approved() and path.is_dir() and path.resolve()==path,'Project folder missing or unapproved.')
    envfile = path/(spec['envFile'] or '.env')
    command = ['docker','compose','--project-directory',str(path),'-p',name,'--env-file',
               str(envfile) if frozen is None and envfile.exists() else '/dev/null']
    # The saved model already contains only the services enabled at review,
    # including any profiles originally selected by the project's environment.
    for profile in spec['profiles'] if frozen is None else ['*']:
        command.extend(['--profile',profile])
    for file in spec['files'] if frozen is None else ['-']:
        command.extend(['-f',str(path/file) if frozen is None else file])
    # Discard the manager's variables. Never print the model or echo CLI errors containing secrets.
    try:
        result = subprocess.run([*command,*args],cwd=path,env={'PATH':os.environ['PATH'],'HOME':'/tmp',
            'DOCKER_HOST':'unix:///var/run/docker.sock','COMPOSE_ANSI':'never'},
            input=frozen,capture_output=True,text=True,errors='replace',
            timeout=45 if args[0]=='config' else 1800)
    except subprocess.TimeoutExpired:
        raise ValueError('Compose timed out. Check the containers before retrying.') from None
    require(result.returncode==0, f'Compose {args[0]} failed for {name}. Check the project files, images, ports and service status on the host.')
    return result.stdout


def render(name,spec):
    model = json.loads(call(name,spec,['config','--format','json']))
    require(model.get('name')==name and model.get('services') and
            all(SERVICE.fullmatch(k) for k in model['services']),'Select at least one valid service or profile.')
    return model


def check(name, spec):
    stacks.validate(name)
    require(name not in stacks.catalogs(), 'This name belongs to an application collection.')
    require(all(k==name or v['path']!=spec['path'] for k,v in index().items()),
            'This directory is already registered.')
    groups = stacks.inventory()
    stacks.check_owner(name,spec['path'],groups)
    return groups


def check_ports(name,model,groups):
    # Test fixed IPv4 bindings for a new deployment. Existing projects may
    # already own their ports. Docker resolves address ranges and IPv6.
    if name in groups:
        return
    fixed = {}
    for service,config in model['services'].items():
        ports = []
        for p in config.get('ports',[]):
            host = p.get('host_ip') or '0.0.0.0'
            port = str(p.get('published',''))
            if (not port.isdigit() or int(port)==0 or p.get('protocol','tcp') not in ('udp','tcp')
                    or ipaddress.ip_address(host).version != 4):
                continue
            ports.append(dict(p,host_ip=host))
        fixed[service] = dict(ports=ports)
    engine.check_ports(fixed)


def describe(model):
    ports, access = [], []
    warnings = ['Trust every file and build context. Deploying Compose can give services control of this server.',
                'Configuration snapshots exclude volume contents, bind data, images, build sources and external files.']
    for name,svc in model['services'].items():
        for port in svc.get('ports',[]):
            ip = port.get('host_ip') or 'all interfaces'
            public = port.get('published') or 'dynamic'
            ports.append(f"{name}  {ip}:{public} → {port['target']}/{port.get('protocol','tcp')}")
            if ip in ('all interfaces','0.0.0.0','::'):
                warnings.append(f'{name} publishes a port on all interfaces. Check network access.')
        if svc.get('build'):
            warnings.append(f'{name} uses a build context. Keep it available and trusted.')
        if (any(svc.get(k) for k in ('privileged','devices','cap_add','security_opt','volumes_from'))
                or any(svc.get(k)=='host' for k in ('network_mode','pid','ipc'))):
            warnings.append(f'{name} requests elevated access or host resources.')
        for v in svc.get('volumes',[]):
            kind = v['type']
            source = v.get('source') or 'anonymous'
            if kind=='bind':
                p = Path(source)
                base = ROOT.parent
                require(not base.is_relative_to(p) and not p.is_relative_to(base),
                        'Keep management files outside application mounts.')
                if source.endswith('docker.sock'):
                    warnings.append(f'{name} can control Docker on this host.')
            else:
                source = f'{kind} · {source}'
            access.append(dict(app=name,source=source,target=v['target'],readonly=bool(v.get('read_only'))))
    return ports,access,list(dict.fromkeys(warnings))


def review(body):
    name = stacks.validate(body['stack'])
    operation = body.get('operation')
    require(operation in OPERATIONS,'Choose a Compose operation.')
    current = record(name)
    if current:
        require(operation!='register','This stack is already registered.')
        spec = {k:current[k] for k in ('path','files','profiles','envFile')}
    else:
        require(operation in ('register','deploy'),'Register this stack first.')
        spec = dict(path=body['path'],files=body['files'],profiles=body.get('profiles',[]),
                    envFile=body.get('envFile',''))
        validate_spec(spec)
    groups = check(name,spec)
    backup = None
    if operation=='restore':
        backup = body.get('backup')
        require(backup in saved(name),'Select a local configuration snapshot.')
        data = json.loads((location(name)/(backup+'.json')).read_text())
        require(data['spec']==spec and data['model']['name']==name and revision(data['model'])==data['digest'],
                'Configuration snapshot does not match this project.')
        model = data['model']
    else:
        model = render(name,spec)
    ports,access,warnings = describe(model)
    if operation!='register':
        check_ports(name,model,groups)
    services = list(model['services'])
    previous = current['services'] if current else []
    omitted = [s for s in previous if s not in services]
    if omitted:
        warnings.append('Services absent from the new configuration remain untouched. Check orphaned containers on the host.')
    summaries = dict(register='Register this project without starting or stopping any containers.',
                     deploy='Apply the Compose files and start the project.',
                     update='Pull available images and apply the current Compose files.',
                     restore='Redeploy the saved configuration. Source files stay unchanged. Deploy uses those files again.')
    result = dict(services=services,add=[s for s in services if s not in previous],
                  remove=[],change=[s for s in services if s in previous],ports=ports,
                  paths={'Project':spec['path']},access=access,warnings=warnings,unchanged=False,summary=summaries[operation])
    return result,dict(stack=name,kind='compose',operation=operation,spec=spec,model=model,
                       current=revision(current),backup=backup)


def snapshot(name,spec,model):
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d-%H%M%S-')+secrets.token_hex(4)
    atomic(location(name)/(stamp+'.json'),encoded(dict(spec=spec,model=model,digest=revision(model))))
    return stamp


def apply(plan):
    name,spec,model = plan['stack'],plan['spec'],plan['model']
    operation = plan['operation']
    groups = check(name,spec)
    current = record(name)
    require(revision(current)==plan['current'],'Registration changed. Review the stack again.')
    frozen = None
    if operation=='restore':
        frozen = encoded(model)
        require(json.loads(call(name,spec,['config','--format','json'],frozen))==model,
                'Compose cannot safely replay this snapshot. Check referenced files and profiles.')
    else:
        require(render(name,spec)==model,'The project changed after review. Preview the current configuration.')
    directory = location(name)
    directory.mkdir(parents=True,exist_ok=True,mode=0o700)
    if operation!='register':
        check_ports(name,model,groups)
        if current and current['model']!=model:
            snapshot(name,spec,current['model'])
        if operation=='update':
            call(name,spec,['pull','--ignore-buildable'])
            require(render(name,spec)==model,'Files changed during the update. Review again.')
        check(name,spec)
        call(name,spec,['up','-d'],frozen)
    atomic(directory/'project.json',encoded(dict(**spec,services=list(model['services']),model=model)))
    print('Registered without changes.' if operation=='register' else 'Compose applied. Check service health in Stacks.')


def action(body, sensitive):
    name = stacks.validate(body['stack'])
    op = body['action']
    current = record(name)
    require(current and op in ACTIONS,'Choose a registered Compose project and a supported action.')
    if op=='forget':
        (location(name)/'project.json').unlink()
        print('Removed registration. Containers, snapshots and source files remain in place.')
        return
    spec = {k:current[k] for k in ('path','files','profiles','envFile')}
    check(name,spec)
    if op=='backup':
        print('Configuration snapshot',snapshot(name,spec,current['model']))
        return
    app = body.get('app')
    require(not app or app in current['services'],'Choose a service in this project.')
    services = [app] if app else current['services']
    args = ['logs','--no-color','--tail','60'] if op=='logs' else [op]
    # Use the reviewed definition for lifecycle actions, even if the host files have changed.
    output = call(name,spec,[*args,*services],encoded(current['model']))
    if op=='logs':
        for service in current['model']['services'].values():
            for key,value in service.get('environment',{}).items():
                if isinstance(value,str) and (len(value)>=8 or re.search('SECRET|KEY|PASS|PRIVATE|TOKEN|AUTH',key,re.I)):
                    sensitive.append(value)
        print(output[-16000:])
    else:
        print('Completed',op,'for',', '.join(services))
