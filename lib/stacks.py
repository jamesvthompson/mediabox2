"""Project identity, discovery and request-local catalog directories."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re

import engine
from settings import PROJECT, ROOT, read_env, require, catalog, public

PUBLIC = public(catalog())

DEFAULT = 'my-stack'
MANAGER = 'mediabox-management'
NAME = re.compile('[a-z0-9][a-z0-9_-]{0,47}')
IDENTITY = 'com.docker.compose.project'


def validate(name):
    require(isinstance(name,str) and NAME.fullmatch(name) and name != MANAGER,
            'Use 1–48 lowercase letters, digits, hyphens or underscores. Start with a letter or digit.')
    return name


def catalog_root(name):
    validate(name)
    return ROOT if name == DEFAULT else ROOT/'projects'/name


@contextmanager
def scope(name):
    directory = catalog_root(name)
    if directory != ROOT:
        require(directory.resolve() == directory, 'Check for linked project folders.')
        directory.mkdir(exist_ok=True, parents=True, mode=0o700)
    token = PROJECT.set(directory)
    try:
        yield
    finally:
        PROJECT.reset(token)


def selected():
    folder = PROJECT.get()
    return DEFAULT if folder in (None,ROOT) else folder.name


def catalogs():
    parent = ROOT/'projects'
    names = [DEFAULT]
    if parent.is_dir() and not parent.is_symlink():
        names.extend(sorted(p.name for p in parent.iterdir()
                            if NAME.fullmatch(p.name) and p.name not in (DEFAULT,MANAGER)
                            and p.is_dir() and not p.is_symlink()))
    return {n:catalog_root(n) for n in names
            if any((catalog_root(n)/f).exists() for f in ('.env','.images.json','.mounts.json','backups'))}


def inventory():
    """A single label-only query. Never read arbitrary container environments."""
    fields = [IDENTITY,IDENTITY+'.working_dir','com.docker.compose.service','com.docker.compose.oneoff']
    fmt = '\t'.join(['{{json (.Label "'+k+'")}}' for k in fields]+['{{json .State}}','{{json .Ports}}','{{json .Status}}'])
    result = engine.run(['docker','ps','-a','--filter','label='+IDENTITY,'--format',fmt],capture=True)
    groups = {}
    for line in result.splitlines():
        name, path, app, oneoff, state, ports, status = map(json.loads,line.split('\t'))
        if not name or name == MANAGER:
            continue
        group = groups.setdefault(name,dict(paths=set(),services={}))
        group['paths'].add(path)
        if not app or oneoff.lower()=='true':
            continue
        if state == 'running':
            if '(unhealthy)' in status:
                state = 'unhealthy'
            elif '(health: starting)' in status:
                state = 'starting'
        svc = group['services'].setdefault(app,dict(name=app,state=state,ports=[]))
        if state != svc['state']:
            svc['state']='mixed'
        if ports:
            svc['ports'].extend(ports.split(', '))
    return groups


def check_owner(name, directory, groups):
    for owner, info in groups.items():
        if owner == name:
            require(info['paths']=={str(directory)},'This project name belongs to another directory.')
        else:
            require(str(directory) not in info['paths'], 'This folder already runs as '+owner+'. Use that project name.')


def summary(name, kind, path, names, groups, backups=(), issue=''):
    info = groups.get(name,{})
    rows = info.get('services',{})
    if info and info['paths'] != {str(path)}:
        issue = 'Project name conflict. Check the Docker working directory.'
        rows = {}
    services = [rows.get(s,dict(name=s,state='missing',ports=[])) for s in names]
    return dict(name=name,kind=kind,path=str(path),services=services,issue=issue,backups=list(backups))


def catalog_summary(name, path, groups):
    try:
        env = read_env(path/'.env')
        require(env['COMPOSE_PROJECT_NAME']==name,'Project name mismatch.')
        return summary(name,'catalog',path,[s for s in env['MEDIABOX_SERVICES'].split() if s in PUBLIC],groups)
    except (ValueError,KeyError,OSError):
        return summary(name,'catalog',path,[],groups,issue='Check the private settings or restore a backup.')


def approved():
    return [Path(p) for p in json.loads(os.environ.get('MB_PROJECTS','[]'))]


def suggestions(groups, registered):
    for folder in approved():
        if str(folder) in registered:
            continue
        existing = next((n for n,info in groups.items() if str(folder) in info['paths']),None)
        files = []
        if folder.is_dir() and not folder.is_symlink():
            for prefix in ('compose','docker-compose'):
                file = next((prefix+ext for ext in ('.yaml','.yml') if (folder/(prefix+ext)).is_file()),None)
                if file:
                    files.append(file)
                    override = next((prefix+ext for ext in ('.override.yaml','.override.yml')
                                     if (folder/(prefix+ext)).is_file()),None)
                    if override:
                        files.append(override)
                    break
        fallback = re.sub('[^a-z0-9_-]','',folder.name.lower()).lstrip('-_')[:48] or 'stack'
        yield dict(path=str(folder),name=existing or fallback,files=files)
