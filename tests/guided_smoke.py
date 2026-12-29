"""Exercise the shipped manager in one disposable Ubuntu guest per guided stack."""
import json
import os
from pathlib import Path
import re
import secrets
import sys

import catalog_smoke as smoke
from web_guest import Manager, ROOT, wait_for

# The expected implementation is deliberately independent of catalog dependency
# resolution. Private helpers and optional apps must never change silently.
RECIPES = {
    'cloud': (['syncthing', 'filebrowser-quantum'], [], set()),
    'books': (['calibre-web-automated', 'komga', 'audiobookshelf'], [], set()),
    'office': (['paperless', 'syncthing'], ['paperless-office'],
               {'paperless-cache', 'paperless-db', 'gotenberg'}),
    'organizer': (['mealie'], ['immich'], {'immich-cache', 'immich-db', 'immich-machine-learning'}),
    'protection': (['duplicati', 'scrutiny', 'gotify', 'uptimekuma'], [],
                   {'scrutiny-collector', 'scrutiny-db'}),
}


def check_presets():
    """Run on the host checkout. Keep the guest cases aligned with the UI."""
    source = (smoke.ROOT/'web/app.js').read_text().split('const presets={', 1)[1]
    apps = smoke.settings.catalog()
    for name, (base, optional, helpers) in RECIPES.items():
        block = re.split(r'\n  [a-z]+:\{', source.split('\n  '+name+':{', 1)[1], maxsplit=1)[0]
        actual = re.findall(r"'([a-z0-9-]+)'", block.split('apps:[', 1)[1].split(']', 1)[0])
        assert actual == base, (name, actual)
        for app in optional:
            assert re.search(r"['\"]?"+re.escape(app)+r"['\"]?:", block), app
        assert set(smoke.settings.resolve(base+optional, apps)) == set(base+optional) | helpers
        assert all(apps[key].get('internal') in base+optional for key in helpers)
        print('Verified preset', name)


def check_layout(name, model, root):
    if name == 'cloud':
        marker = root/'syncthing/Shared/from-syncthing'
        marker.write_text('paired')
        assert smoke.docker('exec', smoke.running()['filebrowser-quantum'],
                            'cat', '/srv/Shared/from-syncthing') == 'paired'
    if name == 'office':
        assert model['paperless']['environment']['PAPERLESS_TIKA_ENABLED'] == '1'
        assert not (root/'paperless/consume').samefile(root/'syncthing')
    if name == 'books':
        assert (root/'calibre-web-automated/ingest').is_dir()
        assert (root/'calibre-web-automated/library').is_dir()
    if name == 'protection':
        collector = model['scrutiny-collector']
        assert not any(collector.get(key) for key in ('devices','cap_add','privileged','volumes'))
        export, = [v for v in model['duplicati']['volumes'] if v['target']=='/mediabox']
        assert export['read_only']
    for app in {'mealie','calibre-web-automated','filebrowser-quantum','duplicati','scrutiny'} & model.keys():
        assert all(p['host_ip']=='127.0.0.1' for p in model[app]['ports']), app


def exercise(name):
    if (not name.startswith('guided-') or name[7:] not in RECIPES or os.getuid()==0
            or os.getenv('MB_FRESH_GUEST')!='1' or os.getenv('DOCKER_HOST')
            or Path('/var/lib/cloud/data/instance-id').read_text().strip()!='mediabox-web-test'):
        raise SystemExit('Disposable Ubuntu test VM required.')
    name = name[7:]
    os.umask(0o077)
    smoke.DOCKER = ['sudo','-n','docker']
    assert smoke.docker('context','show') == 'default'
    api = Manager()
    wait_for(lambda: api.request('health')['ok'], 'HTTPS manager')
    password = secrets.token_urlsafe(24)
    api.request('pair', dict(code=(ROOT/'web/pairing').read_text().strip(), password=password))
    state = api.state()
    smoke.PROJECT = state['project']
    assert not state['installed'] and not smoke.running()
    base, optional, helpers = RECIPES[name]
    selected = base + optional
    expected = set(selected) | helpers
    catalog = {a['id']:a for a in state['apps']}
    assert helpers.isdisjoint(catalog)
    credentials = {key:secrets.token_hex(18) for app in selected for key in catalog[app]['requires']}
    config = dict(state['config'], services=selected)
    plan = api.request('plan', dict(config=config, collection=name, secrets=credentials))
    assert set(plan['services']) == expected and set(plan['companions']) == helpers
    assert not smoke.running()
    print('Reviewed', name, sorted(expected))
    outcome = api.job('apply', dict(id=plan['id']))
    root = ROOT/'appdata'
    env = smoke.settings.read_env(root/'.env')
    assert set(env['MEDIABOX_SERVICES'].split()) == expected == set(smoke.running())
    context = smoke.settings.PROJECT.set(root)
    try:
        model = smoke.engine.Stack(env, smoke.settings.catalog(), root/'.images.json').model()
    finally:
        smoke.settings.PROJECT.reset(context)
    assert not any(model[key].get('ports') for key in helpers)
    for app in selected:
        smoke.ready(app, model)
    check_layout(name, model, root)
    diagnostics = api.job('action', dict(action='doctor'))
    state = api.state()
    assert state['installed'] and not state['issues']
    assert set(state['config']['services']) == set(selected)
    assert {a['id'] for a in state['apps'] if a['selected']} == set(selected)
    assert not any(a['requires'] for a in state['apps'] if a['selected'])
    generated = [env[k] for k in smoke.settings.GENERATED | {'DUPLICATI_KEY'} if k in env]
    public = json.dumps([plan, outcome, diagnostics, state])
    assert not any(value in public for value in [password, *credentials.values(), *generated])
    assert api.request('plan', dict(config=state['config'], collection=name))['unchanged']
    print('PASS', name, 'HTTPS deployment, endpoints, private helpers, settings and diagnostics')


if __name__ == '__main__':
    if sys.argv[1:] == ['--check-presets']:
        check_presets()
    else:
        exercise(sys.argv[1])
