"""Exercise the actual phone and desktop manager on a disposable GitHub runner."""
import base64
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import traceback

from playwright.sync_api import sync_playwright

ROOT = Path.home() / 'mediabox-web'
HOST = os.environ.get('MB_HOST', '')
URL = f'https://{HOST}:8443'
JELLYFIN = 'MediaboxBrowser'
LAUNCH = 'a[data-launch=jellyfin]'
PHONE = dict(viewport={'width': 390, 'height': 844}, is_mobile=True, has_touch=True)
DESKTOP = dict(viewport={'width': 1440, 'height': 900})
step = 'initialization'


def stage(label):
    global step
    step = label
    print(label, flush=True)


def certificate_pin():
    # Trust the ephemeral installer's key only, leaving other certificate checks intact.
    pem = subprocess.check_output(['openssl', 'x509', '-in', ROOT/'web/cert.pem', '-pubkey', '-noout'])
    key = subprocess.check_output(['openssl', 'pkey', '-pubin', '-outform', 'DER'], input=pem)
    return base64.b64encode(hashlib.sha256(key).digest()).decode()


def open_page(browser, profile, errors):
    page = browser.new_page(**profile)
    page.set_default_timeout(30_000)
    page.on('pageerror', lambda error: errors.append(type(error).__name__))
    page.goto(URL, wait_until='domcontentloaded')
    return page


def check_width(page):
    assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth + 1'), 'Horizontal overflow'
    assert not page.locator('#error').count(), 'Manager reported an error'


def credentials(form, password):
    form.locator('input[name=password]').fill(password)
    form.locator('input[name=confirm]').fill(password)
    form.locator('button[type=submit]').click()


def login(page, password, household=False):
    form = page.locator('#login')
    if household:
        form.locator('select[name=role]').select_option('household')
    form.locator('input[name=password]').fill(password)
    form.locator('button[type=submit]').click()
    page.locator('.shell').wait_for()
    check_width(page)


def job(page, submit='#confirm-action', endpoint='action'):
    # Match the newly issued task. A previous success banner can still be visible.
    with page.expect_response(lambda r: r.url == URL+'/api/'+endpoint and r.request.method == 'POST') as event:
        page.locator(submit).click()
    reply = event.value
    assert reply.ok, f'{endpoint} returned HTTP {reply.status}'
    identifier = str(reply.json()['id'])
    page.wait_for_function("""id => {
        const job = document.querySelector('#job');
        return job?.dataset.key === id && ['success', 'failed'].includes(job.dataset.state);
    }""", arg=identifier, timeout=600_000)
    assert page.locator('#job').get_attribute('data-state') == 'success', 'Manager task failed'
    check_width(page)


def verify_player(password):
    # The web setup must create a working Jellyfin account, including after restore.
    client = http.client.HTTPConnection(HOST, 8096, timeout=20)
    try:
        auth = 'MediaBrowser Client="Mediabox", Device="Chrome", DeviceId="ci-web", Version="1.0"'
        client.request('POST', '/Users/AuthenticateByName',
                       json.dumps({'Username': JELLYFIN, 'Pw': password}),
                       {'Authorization': auth, 'Content-Type': 'application/json'})
        reply = client.getresponse()
        assert reply.status == 200 and json.loads(reply.read())['AccessToken'], 'Jellyfin sign-in failed'
    finally:
        client.close()


def provision(page, admin, player):
    stage('Pairing a phone and opening the project overview')
    pairing = ROOT/'web/pairing'
    form = page.locator('#pair')
    form.locator('input[name=code]').fill(pairing.read_text().strip())
    check_width(page)
    credentials(form, admin)
    page.locator('[data-do=new-stack]').wait_for()
    assert not pairing.exists()
    assert page.locator('[data-do=new-compose],[data-do=new-import]').count() == 2
    page.locator('[data-do=new-import]').click()
    assert '--legacy' in page.locator('#dialog').inner_text()
    page.locator('#dialog [data-do=close]').first.click()
    check_width(page)
    page.locator('[data-do=new-stack]').click()
    assert page.locator('[name=stack]').input_value() == 'my-stack'
    page.locator('#name-stack button[type=submit]').click()
    page.locator('[name=preset][value=custom]').wait_for()
    assert page.locator('[name=preset][value=custom]').is_checked()
    assert page.locator('#customize').evaluate('node => node.open')
    assert not page.locator('[name=app]:checked, [name=app][value=overseerr], [name=app][value=minio]').count()
    assert page.locator('#choose-storage').is_disabled()
    assert not page.locator('#player').is_visible()
    page.locator('[name=app][value=tdarr-node]').check()
    assert '2 apps selected' in page.locator('#selection-count').inner_text()
    stage('Checking a monitoring collection without a player or media folders')
    page.locator('[name=preset][value=monitoring]').check()
    assert not page.locator('#player').is_visible()
    page.locator('#choose-storage').click()
    page.locator('#apply').wait_for()
    assert 'Dozzle' in page.locator('#dialog').inner_text()
    assert not page.locator('#storage, [name=gpu], [name=channel]').count()
    check_width(page)
    page.locator('#dialog [data-do=close]').first.click()
    stage('Requiring an explicit server choice for every media collection')
    page.locator('#media-choices summary').first.click()
    selected = page.locator('input[name=app]:checked')
    player_select = page.locator('#player')
    proceed = page.locator('#choose-storage')
    for collection in ('essential','standard','family'):
        page.locator(f'[name=preset][value={collection}]').check()
        assert not page.locator('#customize').evaluate('node => node.open')
        assert player_select.input_value() == '' and proceed.is_disabled()
        assert 'Choose Plex, Jellyfin or Emby' in page.locator('#selection-names').inner_text()
        assert not {'plex','jellyfin','emby'}.intersection(selected.evaluate_all('xs => xs.map(x => x.value)'))
    page.locator('#customize summary').first.click()
    add_on=page.locator('[name=app][value=uptimekuma]')
    add_on.check()
    assert proceed.is_disabled()
    player_select.select_option('emby')
    assert proceed.is_enabled() and add_on.is_checked()
    page.locator('[name=app][value=emby]').uncheck()
    assert proceed.is_disabled() and player_select.input_value() == ''
    add_on.uncheck()
    player_select.select_option('emby')
    proceed.click()
    page.locator('#storage [data-do=back]').click()
    assert player_select.input_value() == 'emby'
    player_select.select_option('')
    assert proceed.is_disabled()
    page.locator('#player').select_option('plex')
    page.locator('#client').select_option('nzbget')
    assert set(selected.evaluate_all('inputs => inputs.map(x => x.value)')) == {
        'plex', 'prowlarr', 'nzbget', 'radarr', 'sonarr', 'seerr'}
    page.locator('[name=preset][value=essential]').check()
    page.locator('#player').select_option('jellyfin')
    assert selected.count() == 1 and selected.first.get_attribute('value') == 'jellyfin'
    check_width(page)
    page.locator('#choose-storage').click()
    assert not page.locator('#storage input[name=DLDIR]').count()
    assert page.locator('#storage input[name=MOVIEDIR]').input_value().startswith(str(ROOT/'appdata/content')+'/')
    check_width(page)
    page.locator('#review').click()
    page.locator('#dialog .diff').filter(has_text='Jellyfin').first.wait_for()
    access = page.locator('#dialog details').filter(has_text='Folder access by app')
    access.locator('summary').click()
    movies = access.locator('.diff').filter(has_text='/media/movies')
    assert 'Read only' in movies.inner_text() and str(ROOT/'appdata/content/movies') in movies.inner_text()
    check_width(page)
    access.locator('summary').click()
    stage('Installing Jellyfin from the phone review screen')
    job(page, '#apply', 'apply')
    page.locator('#setup-jellyfin').click()
    stage('Creating and testing the first Jellyfin account')
    form = page.locator('#jellyfin')
    form.locator('[name=username]').fill(JELLYFIN)
    form.locator('[name=password]').fill(player)
    form.locator('[name=confirm]').fill(player)
    assert form.locator('input[name=libraries][value=movies]').is_checked()
    form.locator('input[name=localOnly]').check()
    job(page, '#jellyfin button[type=submit]')
    assert not page.locator('#setup-jellyfin').count()
    verify_player(player)
    page.locator('#logout').click()
    page.locator('#login').wait_for()
    page.close()


def compose_stack(page):
    stage('Registering and deploying an unrelated Compose project')
    source = Path.home() / 'sample/compose.yaml'
    before = source.read_bytes()
    page.locator('[data-do=new-compose]').click()
    assert page.locator('#register [name=stack]').input_value() == 'sample'
    assert page.locator('#register textarea[name=files]').input_value() == 'compose.yaml'
    page.locator('#register [value=register]').click()
    page.locator('#apply').wait_for()
    assert 'web' in page.locator('#dialog').inner_text()
    job(page, '#apply', 'apply')
    page.locator('a[href="#compose/sample"]').click()
    page.locator('.service .status').filter(has_text='missing').wait_for()
    assert not page.locator('[name=app], #storage, [name=gpu], [name=channel]').count()
    page.locator('[data-do=deploy]').click()
    job(page, '#apply', 'apply')
    page.locator('.service .status').filter(has_text='Running').wait_for()
    for action in ('stop', 'start'):
        page.locator(f'[data-do={action}][data-key=web]').click()
        job(page)
        running = page.locator('.service .status.up')
        assert running.count() == int(action == 'start')
    page.locator('[data-do=action][data-key=backup]').click()
    job(page)
    page.locator('[data-do=restore-config]').first.wait_for()
    assert before == source.read_bytes()
    page.locator('nav a[href="#stacks"]').click()
    page.locator('a[href="#home/my-stack"]').click()
    page.locator('a[data-launch=jellyfin]').wait_for()


def controls(page):
    stage('Checking desktop launch links and stopping and starting one application')
    assert page.locator(LAUNCH).get_attribute('href') == f'http://{HOST}:8096/'
    for action in ('stop', 'start'):
        page.locator('[data-do=app][data-key=jellyfin]').click()
        assert not page.locator('#dialog [data-do=remove]').count()
        assert 'add another one' in page.locator('#dialog').inner_text()
        page.locator(f'#dialog [data-do={action}][data-key=jellyfin]').click()
        job(page)
        assert page.locator(LAUNCH).count() == int(action == 'start')
    stage('Creating a manual backup')
    page.locator('nav a[href="#maintenance/my-stack"]').click()
    for action in ('stop','start'):
        page.locator(f'[data-do={action}][data-key=""]').click()
        page.locator('#dialog-title').filter(has_text='all services in my-stack').wait_for()
        job(page)
    page.locator('[data-do=action][data-key=backup]').click()
    job(page)
    return page.locator('.row').filter(has_text='Manual').locator('[data-do=restore]').first.get_attribute('data-key')


def refresh_storage(page):
    stage('Refreshing storage warnings and space while preserving an unsaved edit')
    page.locator('nav a[href="#storage/my-stack"]').click()
    movies = page.locator('#storage input[name=MOVIEDIR]')
    edited = movies.input_value() + ' draft'
    movies.fill(edited)
    # Simulate a drive change for one response without touching the host filesystem.
    state = page.evaluate("async () => (await fetch('/api/state?stack=my-stack')).json()")
    state['issues'] = ['Check the library disk']
    state['drives'] = [dict(path='/media/test', fs='ext4', readonly=True, free=2**30, total=2**32)]
    page.route(URL+'/api/state?stack=my-stack', lambda route: route.fulfill(json=state), times=1)
    refresh = page.locator('[data-do=refresh]')
    refresh.click()
    page.locator('#issues').filter(has_text='Check the library disk').wait_for()
    page.locator('#drives').filter(has_text='1 GiB free of 4 GiB').wait_for()
    assert 'Read only' in page.locator('#drives').inner_text()
    assert movies.input_value() == edited
    refresh.click()
    page.locator('#issues').filter(has_text='Check the library disk').wait_for(state='hidden')
    assert '/media/test' not in page.locator('#drives').text_content()
    assert movies.input_value() == edited
    check_width(page)


def find_folders(page):
    stage('Previewing real folders and preserving ambiguous or unmatched paths')
    root = ROOT/'appdata/content'
    library = root/'My collection'
    names = ('MoViEs', 'TV Shows', 'MP3', 'Music', 'completed', 'incomplete')
    for name in names:
        (library/name).mkdir(parents=True)
    def preview():
        page.get_by_role('button', name='Find existing folders').click()
        page.get_by_role('button', name=str(root), exact=True).click()
        page.get_by_role('button', name=library.name, exact=True).click()
        page.locator('#dialog [data-do=fill-folders]').wait_for()
    def path(key):
        return page.locator(f'#storage input[name={key}]').input_value()
    original = {k:path(k) for k in ('MOVIEDIR','TVDIR','MUSICDIR','MISCDIR')}
    preview()
    assert 'Multiple matches' in page.locator('#dialog').inner_text()
    assert page.locator('#dialog input[name=matched]').count() == 2
    assert path('MOVIEDIR') == original['MOVIEDIR']
    page.locator('#dialog [data-do=fill-folders]').click()
    assert path('MOVIEDIR') == str(library/'MoViEs')
    assert path('TVDIR') == str(library/'TV Shows')
    assert not page.locator('#storage input[name=DLDIR]').count()
    assert all(path(k) == original[k] for k in ('MUSICDIR','MISCDIR'))
    assert {p.name for p in library.iterdir()} == set(names)
    (library/'Music').rmdir()
    (library/'Downloads').mkdir()
    (library/'misc').mkdir()
    preview()
    page.locator('#dialog input[value=MOVIEDIR]').uncheck()
    page.locator('#dialog [data-do=fill-folders]').click()
    assert not page.locator('#storage input[name=DLDIR]').count()
    assert path('MUSICDIR') == str(library/'MP3')
    assert path('MISCDIR') == str(library/'misc')
    check_width(page)


def share(page, admin, household):
    stage('Enabling a separate household password and sharing only Jellyfin')
    page.locator('nav a[href="#settings/my-stack"]').click()
    mode = page.locator('#refresh-mode')
    assert mode.input_value() == 'manual'
    mode.select_option('live')
    page.locator('nav a[href="#home/my-stack"]').click()
    page.locator('.bar small.status').filter(has_text='Live').wait_for()
    page.locator('nav a[href="#settings/my-stack"]').click()
    assert mode.input_value() == 'live'
    mode.select_option('manual')
    form = page.locator('#household')
    form.locator('[name=current]').fill(admin)
    credentials(form, household)
    page.locator('#household [data-do=disable]').wait_for()
    page.locator('#sharing input[value=jellyfin]').check()
    page.locator('#sharing button[type=submit]').click()
    job(page, '#apply', 'apply')


def verify_household(page, password):
    stage('Checking the household menu in an independent phone session')
    login(page, password, household=True)
    page.locator('.shell.household').wait_for()
    assert page.locator('[data-launch]').count() == 1
    assert page.locator(LAUNCH).get_attribute('href') == f'http://{HOST}:8096/'
    page.goto(URL+'/#settings')
    assert not page.locator('nav, [data-do=app], #preferences, #sharing, #job').count()
    page.locator('#logout').click()
    page.locator('#login').wait_for()
    page.close()


def restore(page, snapshot, player):
    stage('Restoring the saved configuration and verifying Jellyfin sign-in')
    page.bring_to_front()
    page.locator('nav a[href="#maintenance/my-stack"]').click()
    page.locator(f'[data-do=restore][data-key="{snapshot}"]').click()
    job(page)
    page.locator('nav a[href="#settings/my-stack"]').click()
    assert not page.locator('#sharing input[value=jellyfin]').is_checked()
    verify_player(player)


def main():
    if os.getenv('GITHUB_ACTIONS') != 'true' or os.getenv('RUNNER_ENVIRONMENT') != 'github-hosted':
        raise SystemExit('Run only on a disposable GitHub-hosted runner.')
    assert ipaddress.IPv4Address(HOST).is_private
    assert json.loads((ROOT/'installation.json').read_text())['host'] == HOST
    assert not (ROOT/'web/auth.json').exists() and not (ROOT/'appdata/.env').exists()
    admin, player, household = (secrets.token_urlsafe(32) for _ in range(3))
    errors = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=shutil.which('google-chrome'),
            args=['--ignore-certificate-errors-spki-list='+certificate_pin()])
        try:
            provision(open_page(browser, PHONE, errors), admin, player)
            desktop = open_page(browser, DESKTOP, errors)
            login(desktop, admin)
            compose_stack(desktop)
            snapshot = controls(desktop)
            refresh_storage(desktop)
            find_folders(desktop)
            share(desktop, admin, household)
            verify_household(open_page(browser, PHONE, errors), household)
            restore(desktop, snapshot, player)
            assert not errors, 'Unexpected JavaScript errors'
        finally:
            browser.close()
    print('Desktop and phone manager checks passed')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        # Browser diagnostics can include field values. Do not upload traces or credentials.
        line = [frame.lineno for frame in traceback.extract_tb(exc.__traceback__) if frame.filename == __file__]
        print(f'Failed during {step} ({type(exc).__name__}, test lines {line})', file=sys.stderr)
        sys.exit(1)
