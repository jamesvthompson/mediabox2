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


def check_scene(page):
    stage('Checking the lake illustration and both hidden controls with reduced motion')
    page.emulate_media(reduced_motion='reduce')
    page.wait_for_function("document.querySelector('.lake img')?.naturalWidth > 1000")
    image = page.locator('.lake img').bounding_box()
    assert image['height'] > 90 and abs(image['width'] / image['height'] - 3) < .02
    for trigger, target in [('sky-switch', 'secret-star'), ('cabin-switch', 'cabin-lights')]:
        button = page.locator('.' + trigger)
        effect = page.locator('.' + target)
        assert button.get_attribute('aria-pressed') == 'false'
        assert effect.evaluate('el => getComputedStyle(el).opacity') == '0'
        button.click()
        assert button.get_attribute('aria-pressed') == 'true'
        assert effect.evaluate('el => getComputedStyle(el).opacity') == '1'
        assert not page.locator('.lake').evaluate('el => el.getAnimations({subtree:true}).length')
        button.press('Enter')
        assert button.get_attribute('aria-pressed') == 'false'
    page.emulate_media(reduced_motion='no-preference')
    check_width(page)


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


def setup_choices(page):
    stage('Checking first-run choices and import access with advanced options folded away')
    guide = page.locator('[data-do=new-stack][data-key=guide]')
    browse = page.locator('[data-do=new-stack][data-key=browse]')
    back = page.locator('[data-do=setup-back]')
    proceed = page.locator('#choose-storage')
    players = page.locator('#continue-players')
    features = page.locator('#continue-features')
    client = page.locator('#continue-client')
    advice = page.locator('#advice')
    # Keep the release comparison deterministic and independent of external services.
    releases = {
        'sabnzbd': dict(date='2026-10-20', kind='release', archived=False,
                        source='https://github.com/sabnzbd/sabnzbd/releases/latest'),
        'nzbget': dict(date='2026-04-10', kind='release', archived=False,
                       source='https://github.com/nzbgetcom/nzbget/releases/latest'),
    }
    page.route('**/api/releases?*', lambda route: route.fulfill(json={'apps': releases}))

    def answer(key):
        page.locator(f'[data-do=answer][data-key={key}]').click()

    def preset(key):
        page.locator(f'[data-do=preset][data-key={key}]').click()

    def option(name, value):
        return page.locator(f'input[name={name}][value={value}]')

    def choices(name='app'):
        selected = page.locator(f'input[name={name}]:checked')
        return set(selected.evaluate_all('inputs => inputs.map(x => x.value)'))

    def check_player_step():
        assert page.locator('input[type=checkbox][name=player]').count() == 3
        assert not page.locator('[name=feature], [name=client], [name=app]').count()
        assert not choices('player') and players.is_disabled()
        check_width(page)

    def media_template(key, server, expected):
        preset(key)
        check_player_step()
        option('player', server).check()
        players.click()
        assert choices('feature') == expected

    guide.wait_for()
    check_scene(page)
    assert browse.is_visible()
    assert page.locator('#stack-name [name=stack]').input_value() == 'my-stack'
    assert not page.locator('#stack-name [name=stack]').is_visible()
    assert not page.locator('[data-do=new-compose]').is_visible()
    assert not page.locator('[name=app]').count()
    page.locator('[data-do=new-import]').click()
    assert '--legacy' in page.locator('#dialog').inner_text()
    page.locator('#dialog [data-do=close]').first.click()
    check_width(page)

    stage('Getting media server guidance without making an automatic choice')
    guide.click()
    answer('media')
    check_player_step()
    page.locator('#player-help > summary').click()
    page.locator('[data-do=player-help][data-key=local]').click()
    page.locator('#player-tip').filter(has_text='Jellyfin').wait_for()
    assert not choices('player') and players.is_disabled()
    check_width(page)
    option('player', 'jellyfin').check()
    players.click()

    stage('Building the complete media stack from requests, subtitles and alerts')
    assert page.locator('input[type=checkbox][name=feature]').count() == 6
    assert not choices('feature') and not page.locator('[name=client]').count()
    assert not choices('tool')
    assert not option('tool', 'watchstate').is_visible()
    assert not option('tool', 'profilarr').is_visible()
    page.locator('#classics > summary').click()
    assert set(page.locator('#classics input').evaluate_all('items => items.map(x => x.value)')) == {
        'sickchill', 'ombi', 'jackett', 'nzbhydra2', 'nzbget', 'requestrr'}
    option('tool', 'sickchill').check()
    option('tool', 'ombi').check()
    features.click()
    assert choices() == {'jellyfin', 'sickchill', 'ombi'}
    assert not page.locator('[name=client]').count()
    back.click()
    page.locator('#classics > summary').click()
    assert choices('tool') == {'sickchill', 'ombi'}
    for name in ('sickchill', 'ombi'):
        option('tool', name).uncheck()
    # Requests alone should pull in the automation tools.
    for name in ('requests', 'subtitles', 'monitoring'):
        option('feature', name).check()
    assert option('feature', 'automation').is_checked()
    assert option('feature', 'automation').is_disabled()
    assert option('tool', 'profilarr').is_visible()
    option('tool', 'profilarr').check()
    check_width(page)
    features.click()
    assert page.locator('input[type=radio][name=client]').count() == 4
    assert not choices('client') and client.is_disabled()
    check_width(page)
    option('client', 'sabnzbd').check()
    client.click()
    automation = {'sonarr', 'radarr', 'prowlarr'}
    family = automation | {'seerr'}
    complete = family | {'bazarr', 'uptimekuma'}
    assert choices() == complete | {'jellyfin', 'sabnzbd', 'profilarr'}
    assert not page.locator('[name=player], [name=client]').count()
    summary = page.locator('#project-summary').inner_text()
    assert all(name in summary for name in ('Jellyfin', 'Seerr', 'SABnzbd', 'Bazarr'))
    assert not page.locator('#customize').evaluate('node => node.open')
    option('summary-app', 'bazarr').uncheck()
    assert 'bazarr' not in choices()
    option('summary-app', 'bazarr').check()
    assert 'bazarr' in choices()
    page.locator('[data-do=browse-apps]').click()
    page.locator('#category').select_option('Search & indexers')
    assert option('app', 'flaresolverr').is_visible()
    assert not option('app', 'sonarr').is_visible()
    page.locator('#customize > summary').click()
    check_width(page)
    proceed.click()
    assert page.locator('#storage input[name=DLDIR]').is_visible()
    page.locator('#review').click()
    page.locator('#apply').wait_for()
    plan = page.locator('#dialog .diff').first.inner_text()
    assert all(name in plan for name in ('Jellyfin', 'SABnzbd', 'Sonarr', 'Radarr', 'Prowlarr',
                                         'Seerr', 'Bazarr', 'Uptime Kuma'))
    check_width(page)
    page.locator('#dialog [data-do=close]').first.click()
    page.locator('#storage [data-do=back]').click()
    back.click()  # Downloader
    assert choices('client') == {'sabnzbd'}
    back.click()  # Features
    assert {'requests', 'subtitles', 'monitoring'} <= choices('feature')
    back.click()  # Media servers
    assert choices('player') == {'jellyfin'}
    back.click()  # Goal

    stage('Choosing Essential or Advanced without preselecting a player')
    answer('media')
    option('level','essential').check()
    assert page.locator('.steps li').count()==2
    assert players.is_enabled() == bool(choices('player'))
    option('player','jellyfin').check()
    players.click()
    page.locator('#storage').wait_for()
    assert not page.locator('[name=feature], [name=app]').count()
    page.locator('#storage [data-do=back]').click()
    option('level','advanced').check()
    assert page.locator('.steps li').count()==4
    assert not page.locator('#plex-release').is_visible()
    option('player','plex').check()
    channel=page.locator('#plex-release select')
    assert channel.input_value()=='latest'
    channel.select_option('beta')
    assert 'Plex Pass' in channel.locator('option:checked').inner_text()
    check_width(page)
    players.click()
    page.locator('#extra-tools[open]').wait_for()
    assert page.locator('[data-tool=tracearr].suggested').count()==1
    option('feature','automation').check()
    assert page.locator('[data-tool=unpackerr].suggested').count()==1
    option('tool','tracearr').check()
    features.click()
    option('client','gluetun').check()
    client.click()
    proceed.click()
    assert page.locator('#storage [name=channel]').input_value()=='beta'
    page.locator('#review').click()
    page.locator('select[name=GLUETUN_PROVIDER]').select_option('proton-wg')
    assert option('client','gluetun').count()==0
    assert page.locator('[name=GLUETUN_USER]').is_disabled()
    assert 'WireGuard' in page.locator('#vpn-label').inner_text()
    page.locator('#dialog [data-do=close]').first.click()
    page.locator('#storage [data-do=back]').click()
    for _ in range(4):
        back.click()

    stage('Checking advanced projects, managed services and resource estimates')
    def bundle(key):
        page.locator('#advanced-stacks > summary').click()
        assert page.locator('[data-do=bundle]').count()==10
        page.locator(f'[data-do=bundle][data-key={key}]').click()
    for key, app in [('photos','immich'), ('documents','paperless')]:
        bundle(key)
        assert choices()=={app}
        assert not page.locator(f'[name=app][value="{app}-db"]').count()
        proceed.click()
        page.locator('#apply').wait_for()
        assert 'database' in page.locator('.managed').inner_text().lower()
        assert 'Estimated RAM' in page.locator('.budget').inner_text()
        check_width(page)
        page.locator('#dialog [data-do=close]').first.click()
        back.click()
    for key, apps, extra in [
        ('cloud',{'syncthing','filebrowser-quantum'},'tailscale'),
        ('books',{'calibre-web-automated','komga','audiobookshelf'},None),
        ('organizer',{'mealie'},'immich'),
        ('protection',{'duplicati','scrutiny','gotify','uptimekuma'},None),
        ('office',{'paperless','syncthing'},'paperless-office'),
    ]:
        bundle(key)
        assert choices()==apps
        assert not page.locator('[name=player]').count()
        if extra:
            assert not option('option',extra).is_checked()
            option('option',extra).check()
            assert choices()==apps|{extra}
            if key=='office':
                proceed.click()
                page.locator('[name=SYNCTHING_PASS]').fill('temporary-syncthing-password')
                page.locator('#secrets button[type=submit]').click()
                page.locator('#apply').wait_for()
                assert 'Gotenberg' in page.locator('.managed').inner_text()
                assert 'Ports checked' in page.locator('.budget').inner_text()
                assert 'temporary-syncthing-password' not in page.locator('#dialog').inner_text()
                page.locator('#dialog [data-do=close]').first.click()
            option('option',extra).uncheck()
            assert choices()==apps
        check_width(page)
        back.click()
    bundle('live')
    check_player_step()
    back.click()
    bundle('health')
    assert choices()=={'uptimekuma','dozzle','scrutiny','gotify'}
    proceed.click()
    page.locator('[name=GOTIFY_PASS]').fill('test-only-safe-fixture')
    assert not page.locator('[name=MB_DISKS]:checked').count()
    page.locator('#secrets button[type=submit]').click()
    page.locator('#apply').wait_for()
    assert 'Scrutiny' in page.locator('.managed').inner_text()
    page.locator('#dialog [data-do=close]').first.click()
    back.click()
    bundle('private')
    assert not option('app','portainer').count() and not option('app','dozzle').count()
    assert proceed.is_disabled()
    option('app','immich').check()
    proceed.click()
    assert not option('TS_APPS','immich').is_checked()
    option('TS_APPS','immich').check()
    page.locator('[name=TS_AUTHKEY]').fill('tskey-auth-testonlyexample')
    page.locator('#secrets button[type=submit]').click()
    page.locator('#apply').wait_for()
    assert 'tskey-auth-' not in page.locator('#dialog').inner_text()
    page.locator('#dialog [data-do=close]').first.click()
    back.click()
    stage('Choosing server monitoring without a player or media folders')
    answer('monitoring')
    assert not page.locator('[name=player], [name=client]').count()
    assert choices() == {'dozzle', 'uptimekuma'}
    proceed.click()
    page.locator('#apply').wait_for()
    assert 'Dozzle' in page.locator('#dialog').inner_text()
    assert not page.locator('#storage, [name=gpu], [name=channel]').count()
    check_width(page)
    page.locator('#dialog [data-do=close]').first.click()
    back.click()  # Goal
    back.click()  # Start

    stage('Browsing templates and picking individual apps with dependencies')
    browse.wait_for()
    # Simulate colliding published ports for one catalog response, leaving the real apps unchanged.
    state = page.evaluate("async () => (await fetch('/api/state?stack=my-stack')).json()")
    for app in state['apps']:
        if app['id'] in ('sabnzbd', 'nzbget'):
            app['published'] = ['lan:8085/tcp']
    page.route(URL+'/api/state?stack=my-stack', lambda route: route.fulfill(json=state), times=1)
    browse.click()
    page.locator('[data-do=preset][data-key=custom]').wait_for()
    assert page.locator('[data-do=preset]').count() == 6
    check_width(page)
    preset('custom')
    assert page.locator('#customize').evaluate('node => node.open')
    assert not page.locator('[name=app]:checked, [name=app][value=overseerr], [name=app][value=filebrowser]').count()
    assert proceed.is_disabled()
    assert option('app', 'minio').get_attribute('aria-label') == 'Select Silo'
    assert option('app', 'sickchill').is_visible()
    assert not page.locator('[name=player], [name=client]').count()
    assert not page.locator('#customize input[value=homer], #customize input[value=dashy]').count()
    stage('Resolving a simulated downloader port conflict using the newest release recommendation')
    sabnzbd = page.locator('[name=app][value=sabnzbd]')
    sabnzbd.check()
    page.locator('[name=app][value=nzbget]').check()
    advice.filter(has_text='Newest release · SABnzbd').filter(has_text=releases['sabnzbd']['date']).wait_for()
    warning = advice.inner_text()
    assert all(text in warning for text in ('8085', 'SABnzbd', 'NZBGet'))
    assert proceed.is_disabled()
    check_width(page)
    advice.locator('[data-do=drop-choice][data-key=nzbget]').click()
    page.locator('#choose-storage:enabled').wait_for()
    assert choices() == {'sabnzbd'}
    sabnzbd.uncheck()
    page.locator('[name=app][value=tdarr-node]').check()
    assert '2 apps selected' in page.locator('#selection-count').inner_text()
    assert proceed.is_enabled()
    back.click()

    stage('Checking server choice and optional features for each media template')
    media_template('standard', 'emby', {'automation'})
    features.click()
    assert not choices('client') and client.is_disabled()
    back.click()  # Features
    back.click()  # Media servers
    back.click()  # Templates

    stage('Skipping downloads while keeping subtitles and monitoring')
    family_features = {'automation', 'requests'}
    media_template('complete', 'emby', family_features | {'subtitles', 'monitoring'})
    features.click()
    assert not choices('client') and client.is_disabled()
    page.locator('[data-do=skip-downloads]').click()
    # Bazarr needs the organizers even without downloads.
    assert choices() == {'emby', 'sonarr', 'radarr', 'bazarr', 'uptimekuma'}
    assert proceed.is_enabled()
    back.click()
    assert choices('feature') == {'subtitles', 'monitoring'}
    back.click()  # Media servers
    back.click()  # Templates

    stage('Enforcing the media server and downloader choices in Customize')
    media_template('family', 'emby', family_features)
    features.click()
    option('client', 'sabnzbd').check()
    client.click()
    assert choices() == family | {'emby', 'sabnzbd'}
    page.locator('#customize summary').first.click()
    option('app', 'uptimekuma').check()
    option('app', 'emby').uncheck()
    assert proceed.is_disabled()
    assert 'Choose Plex, Jellyfin or Emby' in page.locator('#selection-names').inner_text()
    option('app', 'emby').check()
    option('app', 'sabnzbd').uncheck()
    assert proceed.is_disabled()
    assert 'Choose a downloader' in page.locator('#selection-names').inner_text()
    option('app', 'sabnzbd').check()
    assert proceed.is_enabled()
    proceed.click()
    page.locator('#storage [data-do=back]').click()
    assert choices() == family | {'emby', 'sabnzbd', 'uptimekuma'}

    stage('Editing the downloader, features and players while keeping custom apps')
    back.click()
    assert choices('client') == {'sabnzbd'}
    option('client', 'nzbget').check()
    back.click()
    assert family_features <= choices('feature')
    option('feature', 'subtitles').check()
    back.click()
    assert choices('player') == {'emby'}
    option('player', 'jellyfin').check()
    option('player', 'plex').check()
    advice.filter(has_text='media servers').wait_for()
    assert players.is_enabled()
    check_width(page)
    players.click()
    assert family_features | {'subtitles'} <= choices('feature')
    assert option('tool', 'watchstate').is_visible()
    # NZBGet was chosen on the downloader screen and is also a classic.
    assert choices('tool') == {'nzbget'}
    option('tool', 'watchstate').check()
    features.click()
    assert choices('client') == {'nzbget'}
    client.click()
    assert choices() == complete | {'emby', 'jellyfin', 'plex', 'nzbget', 'watchstate'}
    assert proceed.is_enabled()
    check_width(page)
    proceed.click()
    page.locator('#storage [data-do=back]').click()
    back.click()  # Downloader
    back.click()  # Features
    back.click()  # Media servers
    assert choices('player') == {'emby', 'jellyfin', 'plex'}
    for name in ('emby', 'jellyfin', 'plex'):
        assert players.is_enabled()
        option('player', name).uncheck()
    assert players.is_disabled()
    option('player', 'plex').check()
    players.click()
    assert option('tool', 'watchstate').is_checked()
    option('tool', 'watchstate').uncheck()
    option('feature', 'subtitles').uncheck()
    features.click()
    client.click()
    assert choices() == family | {'plex', 'nzbget', 'uptimekuma'}
    back.click()  # Downloader
    back.click()  # Features
    back.click()  # Media servers
    back.click()  # Templates

    stage('Choosing a standalone player with no extra features or downloader')
    media_template('essential', 'jellyfin', set())
    features.click()
    assert choices() == {'jellyfin'}
    check_width(page)
    proceed.click()


def provision(page, admin, player):
    stage('Pairing a phone and opening the installer')
    pairing = ROOT/'web/pairing'
    form = page.locator('#pair')
    form.locator('input[name=code]').fill(pairing.read_text().strip())
    check_width(page)
    credentials(form, admin)
    setup_choices(page)
    assert not pairing.exists()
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
    stage('Editing the installation plan from review')
    movies_path = page.locator('#storage input[name=MOVIEDIR]').input_value()
    page.locator('[data-do=edit-review]').click()
    player_checkbox = page.locator('[name=review-app][value=jellyfin]')
    player_checkbox.uncheck()
    assert page.locator('#update-review').is_disabled()
    player_checkbox.check()
    page.locator('#other-apps > summary').click()
    office = page.locator('[name=review-app][value=paperless-office]')
    documents = page.locator('[name=review-app][value=paperless]')
    office.check()
    assert documents.is_checked() and documents.is_disabled()
    office.uncheck()
    assert not documents.is_checked() and documents.is_enabled()
    page.locator('#review-search').fill('uptime')
    extra = page.locator('[name=review-app][value=uptimekuma]')
    extra.check()
    check_width(page)
    page.locator('#update-review').click()
    page.locator('#dialog .diff').filter(has_text='Uptime Kuma').first.wait_for()
    page.locator('[data-do=edit-review]').click()
    extra.uncheck()
    page.locator('#update-review').click()
    page.locator('#apply').wait_for()
    assert 'Uptime Kuma' not in page.locator('#dialog').inner_text()
    assert page.locator('#storage input[name=MOVIEDIR]').input_value() == movies_path
    stage('Installing Jellyfin from the phone review screen')
    job(page, '#apply', 'apply')
    page.locator(LAUNCH).wait_for()
    assert page.url == URL+'/#home/my-stack'
    assert page.locator(LAUNCH).get_attribute('target') == '_blank'
    page.locator('#media-checklist summary').click()
    assert 'scan your media folders' in page.locator('#media-checklist').inner_text()
    assert 'Usenet' not in page.locator('#media-checklist').inner_text()
    assert 'Test playback' in page.locator('#media-checklist').inner_text()
    page.locator('#media-checklist [data-do=schedule]').click()
    assert page.locator('#backup-settings [name=frequency]').input_value()=='off'
    assert not page.locator('#backup-settings [name=export]').count()
    check_width(page)
    page.locator('#dialog [data-do=close]').first.click()
    page.locator('#launcher-settings > summary').click()
    assert page.locator('[data-do=update-all]').is_visible()
    assert page.locator('[data-do=catalog]').is_visible()
    check_width(page)
    page.keyboard.press('Escape')
    assert not page.locator('[data-do=update-all]').is_visible()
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
    private_access(page)
    page.locator('#logout').click()
    page.locator('#login').wait_for()
    page.close()


def private_access(page):
    stage('Opening private apps and checking next steps for a failed task')
    # Exercise real catalog metadata without installing more apps or changing host ports.
    endpoint = URL+'/api/state?stack=my-stack'
    state = page.evaluate("async () => (await fetch('/api/state?stack=my-stack')).json()")
    apps = {row['id']: row for row in state['apps']}
    for name in ('mealie', 'filebrowser-quantum', 'calibre-web-automated', 'portainer'):
        apps[name].update(selected=True, status='running', health='')
    apps['plex'].update(selected=True, status='running', health='')
    state['config']['channel']='beta'
    state['updates']=dict(changed=['jellyfin'],unknown=[],checked='2026-01-01T12:00:00Z')
    apps['portainer']['url'] = 'https://127.0.0.1:9443@invalid.example/'
    apps['filebrowser-quantum'].update(url='http://127.0.0.1:8012/', published=['local:8012/tcp'])
    state['jobs'] = [dict(id='failed-test', stack='my-stack', status='failed', action='start',
                          message='Storage changed or missing at /mnt/library.', output='<b>details</b>')]
    page.route(endpoint, lambda route: route.fulfill(json=state), times=1)
    refresh = page.locator('[data-do=refresh]')
    refresh.click()
    page.locator('#job[data-key=failed-test]').click()
    dialog = page.locator('#dialog')
    assert 'Reconnect the original drives' in dialog.inner_text()
    assert not dialog.locator('pre').is_visible()
    dialog.locator('summary').click()
    assert dialog.locator('pre').inner_text() == '<b>details</b>'
    dialog.locator('[data-do=action][data-key=doctor]').click()
    dialog.locator('#confirm-action').wait_for()
    dialog.locator('[data-do=close]').first.click()
    cards = page.locator('.launch')
    stage('Checking Plex Pass account controls with a simulated account and no live credentials')
    for claimed in (False,True):
        page.route(URL+'/api/plex?stack=my-stack',lambda route: route.fulfill(json=dict(
            claimed=claimed,revision='test',version='1.40.0')),times=1)
        cards.locator('[data-do=app][data-key=plex]').click()
        dialog.locator('[data-do=plex-account]').click()
        dialog.locator('p').filter(has_text='Plex Pass').first.wait_for()
        code=dialog.locator('[name=claimCode]')
        if claimed:
            assert not code.count() and 'already linked' in dialog.inner_text()
        else:
            assert code.get_attribute('type')=='password' and code.get_attribute('autocomplete')=='off'
            assert dialog.locator('a').get_attribute('href')=='https://www.plex.tv/claim'
            assert '90 seconds' in dialog.inner_text()
            code.fill('invalid')
            dialog.locator('button[type=submit]').click()
            dialog.locator('#error').wait_for()
            assert not code.input_value()
        dialog.locator('[data-do=close]').first.click()
    assert page.locator('[data-do=update-changed]').count()==1
    assert cards.locator('[data-do=private-access]').count() == 3
    assert not cards.locator('[data-do=private-access][data-key=portainer], a[href*="127.0.0.1"]').count()
    cards.locator('[data-do=private-access][data-key=filebrowser-quantum]').click()
    user = dialog.locator('[name=sshUser]')
    command = dialog.locator('#ssh-command')
    copy = dialog.locator('#ssh-copy')
    for invalid in ('-v', 'user@other', 'name; echo x', '$(id)', 'a' * 33):
        user.fill(invalid)
        assert copy.is_disabled() and not command.input_value()
    user.fill('home-admin')
    expected = f'ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:8012:127.0.0.1:8012 home-admin@{HOST}'
    assert command.input_value() == expected
    assert dialog.locator('a').get_attribute('href') == 'http://127.0.0.1:8012/'
    page.evaluate("""Object.defineProperty(navigator,'clipboard',{configurable:true,
        value:{writeText:async text=>{window.copied=text;}}})""")
    copy.click()
    assert page.evaluate('window.copied') == expected
    page.evaluate('() => {navigator.clipboard.writeText=async()=>{throw new Error()}}')
    copy.click()
    dialog.locator('#ssh-status').filter(has_text='manually').wait_for()
    assert command.evaluate('el => el.selectionStart===0 && el.selectionEnd===el.value.length')
    page.evaluate('delete navigator.clipboard')
    dialog.locator('summary').click()
    assert 'local forwarding' in dialog.inner_text()
    assert dialog.evaluate('el => el.scrollWidth <= el.clientWidth+1')
    check_width(page)
    dialog.locator('[data-do=close]').first.click()
    refresh.click()
    page.locator('#job[data-key=failed-test]').wait_for(state='detached')


def launcher(page):
    stage('Returning to app links and reviewing updates from Settings')
    page.locator(LAUNCH).wait_for()
    assert page.url == URL+'/#home/my-stack'
    check_scene(page)
    private_access(page)
    menu = page.locator('#launcher-settings > summary')
    assert not page.locator('[data-do=update-all]').is_visible()
    menu.click()
    assert 'Add apps' in page.locator('#launcher-settings [data-do=catalog]').inner_text()
    assert 'Update stack' in page.locator('#launcher-settings [data-do=update-all]').inner_text()
    page.locator('[data-do=update-all]').click()
    page.locator('#apply').wait_for()
    assert 'Jellyfin' in page.locator('#dialog .diff').first.inner_text()
    page.locator('#dialog [data-do=close]').first.click()
    menu.click()
    page.locator('[data-do=catalog]').click()
    page.locator('[data-do=add][data-key=uptimekuma]').wait_for()
    page.locator('#category').select_option('classic')
    assert page.locator('.app-card:visible').count() == 6
    assert page.locator('[data-do=add][data-key=jackett]').is_visible()
    assert not page.locator('[data-do=add][data-key=filebrowser]').count()
    check_width(page)
    page.goto(URL)
    page.locator(LAUNCH).wait_for()
    page.locator('a[href="#stacks"]').click()


def desktop_addons(page):
    stage('Choosing music and audiobooks without downloads in a new desktop stack')
    page.locator('[data-do=new-stack][data-key=guide]').click()
    page.locator('[data-do=answer][data-key=media]').click()
    assert page.locator('#continue-players').is_disabled()
    page.locator('[name=player][value=plex]').check()
    check_width(page)
    page.locator('#continue-players').click()
    for key in ('music', 'audiobooks'):
        page.locator(f'[name=feature][value={key}]').check()
    check_width(page)
    page.locator('#continue-features').click()
    assert not page.locator('[name=client]').count()
    selected = page.locator('[name=app]:checked').evaluate_all('inputs => inputs.map(x => x.value)')
    assert set(selected) == {'plex', 'navidrome', 'audiobookshelf'}
    page.locator('#customize summary').first.click()
    page.locator('[name=app][value=navidrome]').uncheck()
    page.locator('[data-do=setup-back]').click()
    page.locator('[name=feature][value=monitoring]').check()
    page.locator('#continue-features').click()
    assert not page.locator('[name=app][value=navidrome]').is_checked()
    assert 'Navidrome' in page.locator('#selection-names').inner_text()
    assert page.locator('[name=app][value=uptimekuma]').is_checked()
    assert page.locator('#choose-storage').is_enabled()
    check_width(page)
    page.goto(URL+'/#stacks')


def compose_stack(page):
    stage('Registering and deploying an unrelated Compose project from Advanced')
    source = Path.home() / 'sample/compose.yaml'
    before = source.read_bytes()
    page.locator('#advanced > summary').wait_for()
    assert not page.locator('[data-do=new-compose]').is_visible()
    page.locator('#advanced > summary').click()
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
        page.locator('.launch [data-do=app][data-key=jellyfin]').click()
        assert not page.locator('#dialog [data-do=remove]').count()
        assert 'add another one' in page.locator('#dialog').inner_text()
        page.locator(f'#dialog [data-do={action}][data-key=jellyfin]').click()
        job(page)
        assert page.locator(LAUNCH).count() == int(action == 'start')
    stage('Saving, hiding and reopening first-run tasks')
    page.locator('#media-checklist > summary').click()
    for key in ('jellyfin','playback','backups'):
        job(page, f'#media-checklist [data-do=toggle-task][data-key={key}]')
    assert not page.locator('#media-checklist').count()
    page.locator('#launcher-settings > summary').click()
    page.locator('[data-do=checklist]').click()
    job(page, '#dialog [data-do=toggle-task][data-key=jellyfin]')
    assert page.locator('#media-checklist').count()==1
    stage('Creating a manual backup')
    page.locator('#launcher-settings > summary').click()
    page.locator('nav a[href="#maintenance/my-stack"]').click()
    page.locator('[data-do=schedule]').click()
    page.locator('[name=frequency]').select_option('weekly')
    page.locator('#backup-settings [name=time]').fill('03:30')
    job(page, '#backup-settings button[type=submit]')
    page.get_by_text('Sunday backup',exact=True).wait_for()
    with page.expect_download() as downloaded:
        page.locator('[data-do=diagnostics]').click()
    report=json.loads(downloaded.value.path().read_text())
    assert report['installed'] and 'config' not in report and 'output' not in json.dumps(report)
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
    state['issues'] = ['Check the library disk', 'Disk full at /mnt/library.']
    state['drives'] = [dict(path='/media/test', fs='ext4', readonly=True, free=2**30, total=2**32)]
    page.route(URL+'/api/state?stack=my-stack', lambda route: route.fulfill(json=state), times=1)
    refresh = page.locator('[data-do=refresh]')
    refresh.click()
    page.locator('#issues').filter(has_text='Check the library disk').wait_for()
    assert 'Free space on the affected drive' in page.locator('#issues').inner_text()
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
    page.locator('#launcher-settings > summary').click()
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
    assert not page.locator('nav, [data-do=app], [data-do=private-access], #launcher-settings, [data-do=update-all], '
                            '[data-do=catalog], #preferences, #sharing, #job').count()
    page.locator('#logout').click()
    page.locator('#login').wait_for()
    page.close()


def restore(page, snapshot, player):
    stage('Restoring the saved configuration and verifying Jellyfin sign-in')
    page.bring_to_front()
    page.locator('#launcher-settings > summary').click()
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
            launcher(desktop)
            desktop_addons(desktop)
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
