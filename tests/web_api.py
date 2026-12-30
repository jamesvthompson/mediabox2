"""End-to-end application lifecycle via the two containers, no credentials in logs."""
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from web_guest import Manager, ROOT

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'lib'))
from settings import catalog, public

assert os.getenv('GITHUB_ACTIONS')=='true' and os.getenv('RUNNER_ENVIRONMENT')=='github-hosted'
api = Manager()
password = secrets.token_urlsafe(24)
api.request('pair',{'code':(ROOT/'web/pairing').read_text().strip(),'password':password})
state = api.state()
assert not state['installed'] and not state['issues'], state['issues']
app_ids = [app['id'] for app in state['apps']]
assert sorted(app_ids)==sorted(public(catalog())), app_ids
assert {'watchstate','profilarr'} <= set(app_ids)
for component in ('worker','web'):
    raw = subprocess.check_output(['docker','inspect','mediabox-management-'+component+'-1'])
    container = json.loads(raw)[0]
    assert container['HostConfig']['ReadonlyRootfs']
    assert any(m['Source']=='/var/run/docker.sock' for m in container['Mounts']) == (component=='worker')
    assert not container['Config']['User'].startswith('0:')
subprocess.run(['docker','exec','mediabox-management-worker-1','python3','-c',
                "from pathlib import Path; assert not any(Path('/opt/mediabox/lib', name).exists() for name in ('mediabox.py','storage.py'))"], check=True)
print(f'{len(app_ids)} entries, pairing, socket isolation, non-root services and headless worker verified')
subprocess.run(['docker','stats','--no-stream','--format','{{.Name}} {{.MemUsage}} {{.CPUPerc}}',
                'mediabox-management-web-1','mediabox-management-worker-1'], check=True)
cfg = state['config']
# The installer owns private dependencies. Verify real Compose port remapping and
# the complete database/worker model without writing any settings or pulling images.
import socket
for name in ('immich-db','gluetun-qbit','scrutiny-collector'):
    api.request('plan',dict(config=dict(cfg,services=[name])),expected=(400,))
with socket.socket() as blocker:
    blocker.bind((api.host, 2283))
    blocker.listen()
    photos=api.request('plan',dict(config=dict(cfg,services=['immich'])))
    assert set(photos['companions'])=={'immich-db','immich-cache','immich-machine-learning'}
    assert len(photos['ports'])==1 and ':2283/' not in photos['ports'][0]
    assert photos['resources']['memory']>0 and photos['resources']['storage']>0
    assert any('busy' in w for w in photos['warnings'])
    assert not (ROOT/'appdata/immich-db').exists()
# Combine all ten additions in one preview without authenticating with a provider.
together = ['jellyfin','plex','immich','paperless','scrutiny','tracearr','dispatcharr',
            'gotify','unpackerr','filebrowser-quantum','gluetun','tailscale']
fixtures = dict(GLUETUN_PROVIDER='protonvpn', GLUETUN_USER=secrets.token_hex(12),
                GLUETUN_PASS=secrets.token_hex(16),TS_APPS='jellyfin,immich',
                TS_AUTHKEY='tskey-auth-'+secrets.token_hex(16),
                **{k:secrets.token_hex(16) for k in ('GOTIFY_PASS','UNPACKERR_PASS','QUANTUM_PASS')})
combined = api.request('plan',dict(collection='live',config=dict(cfg,services=together),secrets=fixtures))
assert len(combined['companions'])==10 and len(combined['services'])==22
assert not any(v in json.dumps(combined) for k,v in fixtures.items() if k not in ('GLUETUN_PROVIDER','TS_APPS'))
assert not api.state()['installed']
print('All ten options rendered together with private dependencies and no credential disclosures')
for collection in ('essential','standard','family','live'):
    rejected=api.request('plan',dict(collection=collection,config=dict(cfg,services=['radarr'])),expected=(400,))
    assert 'Plex, Jellyfin or Emby' in rejected['error']
for server in ('plex','jellyfin','emby'):
    proposal=api.request('plan',dict(collection='essential',config=dict(cfg,services=[server])))
    assert proposal['services']==[server]
players = ['plex','jellyfin','emby']
proposal = api.request('plan',dict(collection='essential',config=dict(cfg,services=players)))
assert set(proposal['services'])==set(players)
assert {row['app'] for row in proposal['access'] if row['readonly'] and
        row['source']==cfg['paths']['MOVIEDIR']}==set(players)
print('Media collections require a server and all three can share the same library')
cfg['services'] = ['jellyfin']
cfg['enabledPaths'] = ['MOVIEDIR']
def plan(refresh=()):
    return api.request('plan',dict(config=cfg,update=list(refresh)))
def apply(p):
    global cfg
    api.job('apply',dict(id=p['id']))
    api.request('apply',dict(id=p['id']),expected=(400,409))
    latest = api.state()
    assert not latest['issues']
    cfg = latest['config']
bad = dict(cfg, paths=dict(cfg['paths'], MOVIEDIR='/etc'))
api.request('plan',{'config':bad},expected=(400,))
extra = str(ROOT/'appdata/content/Movies 2')
preview = api.request('plan',dict(config=dict(cfg,extra=dict(MOVIEDIR=[extra]))))
assert extra in preview['paths'].values()
assert dict(app='jellyfin',source=extra,target='/media/movies-2',readonly=True) in preview['access']
p = plan()
api.request('apply',dict(id=preview['id']),expected=(400,409))
assert not (ROOT/'appdata/content').exists() and p['add']==['jellyfin']
apply(p)
assert set(os.listdir(ROOT/'appdata/content'))=={'movies'}
tip = next(app['tip'] for app in api.state()['apps'] if app['id']=='jellyfin')
assert '/media/movies' in tip and '/media/tv' not in tip
assert plan()['unchanged']
assert api.state()['setup']=={'jellyfin':False,'backups':False,'playback':False}
api.job('action',dict(action='setup-task',task='playback',done=True))
api.job('action',dict(action='setup-task',task='backups',done=True))
assert api.state()['setup']=={'jellyfin':False,'backups':True,'playback':True}
assert api.state()['backupPolicy']['frequency']=='off'
api.job('action',dict(action='setup-task',task='jellyfin',done=True))
assert api.state()['setup']['jellyfin']
api.job('action',dict(action='setup-task',task='jellyfin',done=False))
assert not api.state()['setup']['jellyfin']
api.job('action',dict(action='scan-updates'))
updates=api.state()['updates']
assert updates['checked'] and not updates['unknown'], updates
api.request('action',dict(action='scheduled-backup'),expected=(400,))
assert not api.state()['backupPolicy']['export']
report=api.request('diagnostics?stack=my-stack')
assert report['apps'][0]['id']=='jellyfin'
assert not any(s in json.dumps(report) for s in (api.host,password,str(ROOT),'output','message','config'))
print('Setup progress, registry check, private scheduler and redacted support report verified')
print('No arbitrary directories, no replay, no unused media folders')
api.job('action',dict(action='doctor'))
api.job('action',dict(action='gpu-test'))
api.job('action',dict(action='storage-check'))
api.job('action',dict(action='backup'))
snapshot = api.state()['backups'][0]['id']
info=api.request('recovery?stack=my-stack&snapshot='+snapshot)
assert info['snapshot']==snapshot and info['services']==['jellyfin']
assert api.state()['backupPolicy']['lastSuccess']
def player_started():
    return subprocess.check_output(['docker','inspect','--format','{{.State.StartedAt}}',
                                    'my-stack-jellyfin-1'])
started = player_started()
other_tab = dict(cfg,services=list(cfg['services']),keep=1)
cfg['services'].append('prowlarr')
apply(plan())
assert player_started()==started
rejected = api.request('plan',dict(config=other_tab),expected=(400,))
assert 'Reload the page' in rejected['error']
assert 'prowlarr' in api.state()['config']['services']
assert api.state()['setup']['playback'] and not api.state()['setup']['prowlarr']
rejected=api.request('plan',dict(collection='custom',config=dict(cfg,services=['prowlarr'])),expected=(400,))
assert 'replacement' in rejected['error']
replace=api.request('plan',dict(config=dict(cfg,services=['emby','prowlarr'])))
assert replace['remove']==['jellyfin'] and replace['add']==['emby']
assert player_started()==started
print('Stale edits from another device blocked before review')
print('Adding an independent application kept Jellyfin running')
rows = {a['id']:a for a in api.state()['apps']}
assert all(rows[k]['status']=='running' for k in cfg['services'])
apply(plan(['prowlarr']))
api.job('action',dict(action='stop',app='prowlarr'))
api.job('action',dict(action='start',app='prowlarr'))
api.job('action',dict(action='restart',app='prowlarr'))
print('Individual updates, stop, start and restart passed')
cfg['services'].remove('prowlarr')
apply(plan())
assert (ROOT/'appdata/prowlarr').is_dir()
api.job('action',dict(action='restore',snapshot=snapshot))
assert api.state()['config']['services']==['jellyfin']
assert password not in json.dumps(api.state())
print('Removal retained application data. Verified backup restored successfully.')

