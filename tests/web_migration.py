"""Import into a new manager directory, then verify that legacy data stays intact."""
import json
import os
from pathlib import Path
import secrets
import subprocess

from web_guest import Manager, ROOT, wait_for

assert os.getenv('GITHUB_ACTIONS')=='true' and os.getenv('RUNNER_ENVIRONMENT')=='github-hosted'
old = Path.home()/'old-media'
content = Path.home()/'content'
assert not list(old.iterdir()) and not list(content.iterdir())
paths = dict(DLDIR=content, TVDIR=content/'TVShows', MOVIEDIR=content/'Movies',
             MUSICDIR=content/'MP3', MISCDIR=content/'misc')
for p in paths.values():
    p.mkdir(exist_ok=True)
(paths['MOVIEDIR']/'untouched.txt').write_text('media')
(old/'jellyfin').mkdir()
(old/'jellyfin/marker').write_text('legacy')
(old/'.mediabox_state').write_text('legacy')
(old/'.env').write_text(''.join(f'{k}="{v}"\n' for k,v in paths.items()))
(old/'docker-compose.yml').write_text("services:\n  jellyfin:\n    image: unused\n")
def original():
    return {p:p.read_bytes() for root in (old,content) for p in root.rglob('*') if p.is_file()}
before = original()
password = secrets.token_urlsafe(24)
api = Manager()
api.request('pair',dict(code=(ROOT/'web/pairing').read_text().strip(),password=password))
cfg = api.state()['config']
api.request('plan',dict(config=cfg,legacy=str(content)),expected=(400,))
p = api.request('plan',dict(config=cfg,legacy=str(old)))
assert p['add']==['jellyfin'] and p['paths']['TVDIR']==str(paths['TVDIR'])
assert not (ROOT/'appdata/jellyfin').exists()
api.job('apply',dict(id=p['id']))
state = api.state()
assert not state['jellyfinNew'] and state['config']['paths']=={k:str(v) for k,v in paths.items()}
assert (ROOT/'appdata/jellyfin/marker').read_text()=='legacy'
assert original()==before
assert not (content/'completed').exists()
print('Imported legacy app data, kept case-sensitive real library names and original files')
api.job('action',{'action':'stop'})
before_cert = (ROOT/'web/cert.pem').read_bytes()
subprocess.run(['bash','install.sh','--ip',api.host,'--detach-legacy'],check=True,stdout=subprocess.DEVNULL)
assert not json.loads((ROOT/'installation.json').read_text())['legacy']
assert str(old) not in (ROOT/'compose.yaml').read_text()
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

