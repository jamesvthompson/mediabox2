"""Live HTTPS, Docker and storage test. Only runs inside a clean GitHub-hosted VM."""
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess

from web_guest import Manager, ROOT

assert os.getenv('GITHUB_ACTIONS')=='true' and os.getenv('RUNNER_ENVIRONMENT')=='github-hosted'
api = Manager()
api.request('pair',dict(code=(ROOT/'web/pairing').read_text().strip(),password=secrets.token_urlsafe(24)))
folder = Path.home()/'sample'
old = Path.home()/'old-media'
content = Path.home()/'content'
for child in ('Movies','TVShows','MP3','misc','downloads'):
    (content/child).mkdir()
(old/'jellyfin').mkdir()
(old/'jellyfin/marker').write_text('sentinel')
(old/'.env').write_text(f"""DLDIR={content}/downloads
TVDIR={content}/TVShows
MOVIEDIR={content}/Movies
MUSICDIR={content}/MP3
MISCDIR={content}/misc
PMSTAG=public
CIDR_ADDRESS=192.168.0.0/24
""")
(old/'docker-compose.yml').write_text('services:\n  jellyfin:\n    image: never-executed\n')
(folder/'page.html').write_text('isolated')
secret=secrets.token_hex(18)
(folder/'site.env').write_text('TITLE=first\nPRIVATE='+secret+'\n')
(folder/'compose.yaml').write_text("""services:
  web:
    image: nginx:alpine
    restart: unless-stopped
    ports: ["127.0.0.1:18765:80"]
    environment:
      TITLE: ${TITLE}
      PRIVATE: ${PRIVATE}
    volumes:
      - ./page.html:/usr/share/nginx/html/index.html:ro
  db:
    image: postgres:16-alpine
    profiles: [data]
    environment:
      POSTGRES_PASSWORD: ${PRIVATE}
    volumes:
      - data:/var/lib/postgresql/data
volumes:
  data:
""")
(folder/'override.yml').write_text('services:\n  web:\n    labels:\n      release: "team"\n')
reg = dict(kind='compose',stack='sample',operation='register',path=str(folder),
           files=['compose.yaml','override.yml'],profiles=['data'],envFile='site.env')
custom = dict(kind='compose',stack='sample')


def docker(*args):
    return subprocess.check_output(['docker',*args],text=True).strip()


def apply(body):
    p=api.request('plan',body)
    assert secret not in json.dumps(p)
    api.job('apply',dict(id=p['id']))
    return p


def operation(action,**kwargs):
    return api.job('action',dict(custom,action=action,**kwargs))


def container(name):
    return json.loads(docker('inspect',name))[0]


def unchanged():
    return tuple(container(n)['State']['StartedAt'] for n in ('library-jellyfin-1','monitor-uptimekuma-1'))


assert api.request('stacks')['available'][0]['path']==str(folder)
api.request('plan',dict(reg,path=str(old)),expected=(400,))
api.request('plan',dict(reg,stack='mediabox-management'),expected=(400,))
api.request('plan',dict(reg,files=['../sample/compose.yaml']),expected=(400,))
preview=api.request('plan',reg)
assert set(preview['services'])=={'db','web'} and len(preview['access'])==2
(folder/'site.env').write_text('TITLE=second\nPRIVATE='+secret+'\n')
assert 'changed' in api.job('apply',dict(id=preview['id']),failure=True)
apply(reg)
assert not docker('ps','-aq','--filter','label=com.docker.compose.project=sample')
with socket.socket() as blocker:
    blocker.bind(('127.0.0.1',18765))
    blocker.listen()
    conflict=api.request('plan',dict(custom,operation='deploy'),expected=(400,))
    assert 'already in use' in conflict['error']
apply(dict(custom,operation='deploy'))
assert 'TITLE=second' in container('sample-web-1')['Config']['Env']
assert container('sample-web-1')['Config']['Labels']['release']=='team'
assert container('sample-db-1')['Mounts'][0]['Type']=='volume'
dbid=container('sample-db-1')['Id']
print('Read-only registration, stale review, profiles, env, override, file bind and named volume passed')

monitor=api.request('state?stack=monitor')['config']
monitor['services']=['uptimekuma']
assert not apply(dict(stack='monitor',config=monitor))['paths']
assert not (ROOT/'appdata/projects/monitor/content').exists()
library=api.request('state?stack=library')['config']
apply(dict(stack='library',config=library,legacy=str(old),legacyServices=['jellyfin']))
assert (ROOT/'appdata/projects/library/jellyfin/marker').read_text()=='sentinel'
assert (old/'jellyfin/marker').read_text()=='sentinel'
started=unchanged()
assert len(api.request('stacks')['stacks'])==3
api.request('state?stack=sample',expected=(400,))
api.request('plan',dict(reg,stack='monitor'),expected=(400,))
operation('stop',app='web')
assert container('sample-web-1')['State']['Status']=='exited'
assert container('sample-db-1')['State']['Running']
operation('start',app='web')
operation('restart',app='web')
operation('logs',app='web')
operation('backup')
item=next(i for i in api.request('stacks')['stacks'] if i['name']=='sample')
backup=item['backups'][0]
(folder/'site.env').write_text('TITLE=third\nPRIVATE='+secret+'\n')
files = {f:f.read_bytes() for f in folder.iterdir()}
apply(dict(custom,operation='update'))
assert 'TITLE=third' in container('sample-web-1')['Config']['Env']
apply(dict(custom,operation='restore',backup=backup))
assert 'TITLE=second' in container('sample-web-1')['Config']['Env']
assert all(f.read_bytes()==data for f,data in files.items())
assert unchanged()==started
assert secret not in json.dumps(api.request('stacks'))
assert container('sample-db-1')['Id']==dbid
operation('forget')
overview=api.request('stacks')
assert any(i['name']=='sample' for i in overview['unmanaged'])
assert container('sample-web-1')['State']['Running']
original_id=container('sample-web-1')['Id']
apply(reg)
assert container('sample-web-1')['Id']==original_id and unchanged()==started
assert not any(i['name']=='sample' for i in api.request('stacks')['unmanaged'])
print('Registered running Compose containers without recreating them')
print('Three isolated stacks, configuration replay, original files, privileges and unmanaged containers passed')
