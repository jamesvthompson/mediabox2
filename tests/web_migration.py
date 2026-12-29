"""Import into a new manager directory, then verify that legacy data stays intact."""
import json
import os
from pathlib import Path
import secrets
import subprocess

from web_guest import Manager, ROOT, wait_for

assert os.getenv('GITHUB_ACTIONS')=='true' and os.getenv('RUNNER_ENVIRONMENT')=='github-hosted'
old = Path.home()/'old-media'
external = Path.home()/'content'
assert not list(old.iterdir()) and not list(external.iterdir())
content = old/'content'
paths = dict(DLDIR=content, TVDIR=external/'TVShows', MOVIEDIR=content/'Movies',
             MUSICDIR=content/'MP3', MISCDIR=content/'misc')
for p in paths.values():
    p.mkdir(exist_ok=True)
(paths['MOVIEDIR']/'untouched.txt').write_text('media')
(old/'jellyfin').mkdir()
(old/'jellyfin/marker').write_text('legacy')
# tom472/mediabox writes .env directly and does not create a .mediabox_state.
# One user-customised path is outside the old tree and two use relative paths.
(paths['TVDIR']/'untouched.txt').write_text('show')
(old/'sonarr').mkdir()
(old/'sonarr/marker').write_text('unselected')
(old/'homer').mkdir()
(old/'homer/env.txt').write_text('dashboard-secret')
source = dict(paths, TVDIR=os.path.relpath(paths['TVDIR'], old), MOVIEDIR='content/Movies')
(old/'.env').write_text('PMSTAG=public\nCIDR_ADDRESS=192.168.1.0/24\nPIAPASS=fixture-only\n' +
                        ''.join(f'{k}={v}\n' for k,v in source.items()))
(old/'docker-compose.yml').write_text(
    "services:\n  jellyfin:\n    image: unused\n  sonarr:\n    image: unused\n  minio:\n    image: unused\n"
    "  homer:\n    image: unused\n  dashy:\n    image: unused\n")
def original():
    return {p:p.read_bytes() for root in (old,external) for p in root.rglob('*') if p.is_file()}

def check_worker(attached):
    # Check the actual mount view, including the nested writable bind on Linux.
    subprocess.run(['docker','compose','-p','mediabox-management','-f',str(ROOT/'compose.yaml'),
                    'exec','-T','worker','python3','-c',"""
import os, sys, tempfile
from pathlib import Path
old = Path(sys.argv[1])
assert (old/'.env').is_file() == (sys.argv[2]=='True')
assert not os.access(old, os.W_OK) and not os.access(old/'jellyfin', os.W_OK)
with tempfile.NamedTemporaryFile(dir=old/'content') as f:
    f.write(b'approved')
""",str(old),str(attached)],check=True)

before = original()
password = secrets.token_urlsafe(24)
subprocess.run(['bash','install.sh','--ip',Manager().host,'--storage',str(content)],
               check=True,stdout=subprocess.DEVNULL)
check_worker(True)
api = Manager()
api.request('pair',dict(code=(ROOT/'web/pairing').read_text().strip(),password=password))
api.request('browse?path='+str(old/'jellyfin'),expected=(400,))
state = api.state()
info = state['legacyInfo']
assert info['targets'] == ['jellyfin', 'sonarr'] and info['manual'] == ['minio', 'homer', 'dashy'] and not info['issue']
cfg = state['config']
api.request('plan',dict(config=cfg,legacy=str(content)),expected=(400,))
api.request('plan',dict(config=cfg,legacy=str(old),legacyServices=['plex']),expected=(400,))
selection = dict(config=cfg,legacy=str(old),legacyServices=['jellyfin'])
stale = api.request('plan',selection)
(old/'.env').write_bytes(before[old/'.env'] + b'# changed after preview\n')
assert 'changed' in api.job('apply', dict(id=stale['id']), failure=True).lower()
assert not (ROOT/'appdata/jellyfin').exists()
(old/'.env').write_bytes(before[old/'.env'])
p = api.request('plan',selection)
assert all(name in ' '.join(p['warnings']) for name in ('homer', 'dashy'))
assert all(secret not in json.dumps([api.state(),p]) for secret in ('fixture-only', 'dashboard-secret'))
assert p['add']==['jellyfin'] and p['paths']['TVDIR']==str(paths['TVDIR'])
assert not (ROOT/'appdata/jellyfin').exists()
api.job('apply',dict(id=p['id']))
state = api.state()
assert not state['jellyfinNew'] and state['config']['paths']=={k:str(v) for k,v in paths.items()}
assert (ROOT/'appdata/jellyfin/marker').read_text()=='legacy'
assert not any((ROOT/'appdata'/name).exists() for name in ('sonarr','minio','homer','dashy'))
assert 'fixture-only' not in (ROOT/'appdata/.env').read_text()
assert original()==before
assert not (content/'completed').exists()
print('Imported legacy app data, kept case-sensitive real library names and original files')
api.job('action',{'action':'stop'})
before_cert = (ROOT/'web/cert.pem').read_bytes()
subprocess.run(['bash','install.sh','--ip',api.host,'--detach-legacy'],check=True,stdout=subprocess.DEVNULL)
assert not json.loads((ROOT/'installation.json').read_text())['legacy']
worker = json.loads((ROOT/'compose.yaml').read_text())['services']['worker']
assert not worker['environment']['MB_LEGACY']
assert {v['source'] for v in worker['volumes'] if Path(v['source']).is_relative_to(old)} == {str(content)}
check_worker(False)
assert (ROOT/'web/cert.pem').read_bytes()==before_cert and not (ROOT/'web/pairing').exists()
api = Manager()
api.request('login',dict(role='admin',password=password))
def ready():
    state = api.state()
    if all(j['status'] not in ('queued','running') for j in state['jobs']):
        return state
state = wait_for(ready,'manager reinstall')
assert next(a for a in state['apps'] if a['id']=='jellyfin')['status']=='stopped'
api.job('action',{'action':'start'})
assert original()==before
print('Reinstall retained pairing, approvals, data, TLS identity and paused app state')

# Exercise managed dependencies on an imported stack. The old tree stays detached.
cfg=api.state()['config']
upgrade=api.request('plan',dict(config=dict(cfg,services=['jellyfin','tracearr'])))
assert set(upgrade['add'])=={'tracearr','tracearr-cache','tracearr-db'}
api.job('apply',dict(id=upgrade['id']))
after=api.state()
assert after['config']['services']==['jellyfin','tracearr'] and after['config']['paths']==cfg['paths']
assert all(a['status']=='running' for a in after['apps'] if a['selected'])
refresh=api.request('plan',dict(config=after['config'],update=['tracearr']))
assert set(refresh['change'])=={'tracearr','tracearr-db','tracearr-cache'}
api.job('apply',dict(id=refresh['id']))
remove=api.request('plan',dict(config=dict(api.state()['config'],services=['jellyfin'])))
assert set(remove['remove'])==set(upgrade['add'])
api.job('apply',dict(id=remove['id']))
assert api.state()['config']['services']==['jellyfin']
assert (ROOT/'appdata/tracearr-db/PG_VERSION').is_file()
assert (ROOT/'appdata/jellyfin/marker').read_text()=='legacy'
assert original()==before
print('Legacy stack gained and removed an analytics group with data retained and original folders unchanged')

