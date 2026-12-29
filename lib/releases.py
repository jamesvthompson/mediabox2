"""Optional public release metadata. Never read stack files or use caller-supplied URLs."""
from concurrent.futures import ThreadPoolExecutor, wait
from datetime import datetime, timezone
import http.client
import json
import threading
import time

# Public upstream and, where available, the catalog image tag on Docker Hub.
# Jellyseerr's former repository now points to Seerr, a different application.
SOURCES = {
    'syncthing': ('syncthing/syncthing', ''),
    'calibre-web-automated': ('crocodilestick/Calibre-Web-Automated', ''),
    'mealie': ('mealie-recipes/mealie', ''),
    'paperless-office': ('apache/tika', 'apache/tika:3.3.1.0'),
    'tracearr': ('connorgallopo/Tracearr', ''),
    'dispatcharr': ('Dispatcharr/Dispatcharr', ''),
    'unpackerr': ('Unpackerr/unpackerr', ''),
    'gluetun': ('qdm12/gluetun', ''),
    'scrutiny': ('AnalogJ/scrutiny', ''),
    'gotify': ('gotify/server', ''),
    'tailscale': ('tailscale/tailscale', ''),
    'filebrowser-quantum': ('gtsteffaniak/filebrowser', ''),
    'immich': ('immich-app/immich', ''),
    'paperless': ('paperless-ngx/paperless-ngx', ''),
    'audiobookshelf': ('audiobookshelf/audiobookshelf', ''),
    'autobrr': ('autobrr/autobrr', ''),
    'bazarr': ('morpheus65535/bazarr', 'linuxserver/bazarr:latest'),
    'byparr': ('ThePhaseless/Byparr', ''),
    'cleanuparr': ('Cleanuparr/Cleanuparr', ''),
    'couchpotato': ('CouchPotato/CouchPotatoServer', 'linuxserver/couchpotato:7260c12f-ls82'),
    'delugevpn': ('deluge-torrent/deluge', 'binhex/arch-delugevpn:latest'),
    'dozzle': ('amir20/dozzle', 'amir20/dozzle:latest'),
    'duplicati': ('duplicati/duplicati', 'linuxserver/duplicati:latest'),
    'emby': ('MediaBrowser/Emby.Releases', 'linuxserver/emby:latest'),
    'filebrowser': ('filebrowser/filebrowser', 'hurlenko/filebrowser:latest'),
    'fileflows': ('', 'revenz/fileflows:latest'),
    'flaresolverr': ('FlareSolverr/FlareSolverr', ''),
    'glances': ('nicolargo/glances', 'nicolargo/glances:latest-full'),
    'headphones': ('rembo10/headphones', 'linuxserver/headphones:a78f38c1-ls156'),
    'jackett': ('Jackett/Jackett', 'linuxserver/jackett:latest'),
    'jellyfin': ('jellyfin/jellyfin', 'jellyfin/jellyfin:latest'),
    'jellyseerr': ('', 'fallenbagel/jellyseerr:2.7.3'),
    'komga': ('gotson/komga', 'gotson/komga:latest'),
    'lidarr': ('Lidarr/Lidarr', 'linuxserver/lidarr:latest'),
    'maintainerr': ('Maintainerr/Maintainerr', ''),
    'metube': ('alexta69/metube', 'alexta69/metube:latest'),
    'minio': ('pgsty/silo', 'pgsty/silo:latest'),
    'navidrome': ('navidrome/navidrome', 'navidrome/navidrome:latest'),
    'netdata': ('netdata/netdata', 'netdata/netdata:latest'),
    'nzbget': ('nzbgetcom/nzbget', 'linuxserver/nzbget:latest'),
    'nzbhydra2': ('theotherp/nzbhydra2', 'linuxserver/nzbhydra2:latest'),
    'ombi': ('Ombi-app/Ombi', 'linuxserver/ombi:latest'),
    'overseerr': ('sct/overseerr', 'linuxserver/overseerr:v1.35.0-ls159'),
    'plex': ('', 'plexinc/pms-docker:latest'),
    'portainer': ('portainer/portainer', 'portainer/portainer-ce:latest'),
    'profilarr': ('Dictionarry-Hub/profilarr', ''),
    'prowlarr': ('Prowlarr/Prowlarr', 'linuxserver/prowlarr:latest'),
    'qbittorrentvpn': ('qbittorrent/qBittorrent', 'binhex/arch-qbittorrentvpn:latest'),
    'radarr': ('Radarr/Radarr', 'linuxserver/radarr:latest'),
    'requestrr': ('thomst08/requestrr', 'thomst08/requestrr:latest'),
    'sabnzbd': ('sabnzbd/sabnzbd', 'linuxserver/sabnzbd:latest'),
    'seerr': ('seerr-team/seerr', ''),
    'sickchill': ('SickChill/sickchill', 'sickchill/sickchill:latest'),
    'sonarr': ('Sonarr/Sonarr', 'linuxserver/sonarr:latest'),
    'speedtest': ('alexjustesen/speedtest-tracker', 'linuxserver/speedtest-tracker:latest'),
    'sqlitebrowser': ('sqlitebrowser/sqlitebrowser', 'linuxserver/sqlitebrowser:latest'),
    'tautulli': ('Tautulli/Tautulli', 'tautulli/tautulli:latest'),
    'tdarr': ('', 'haveagitgat/tdarr:latest'),
    'tdarr-node': ('', 'haveagitgat/tdarr_node:latest'),
    'tubesync': ('meeb/tubesync', ''),
    'tunarr': ('chrisbenincasa/tunarr', 'chrisbenincasa/tunarr:latest'),
    'uptimekuma': ('louislam/uptime-kuma', 'louislam/uptime-kuma:2'),
    'watchstate': ('arabcoders/watchstate', ''),
    'watchtower': ('nicholas-fedor/watchtower', 'nickfedor/watchtower:latest'),
    'wizarr': ('wizarrrr/wizarr', ''),
}
# Confirmed via the upstream GitHub repository's archived flag. Silo, the
# maintained image used by the minio module, has a separate upstream.
ARCHIVED = {'couchpotato':True, 'filebrowser':True, 'overseerr':True}
ARCHIVE_CHECKS = {}
LIMIT = 1024 * 1024
POOL = ThreadPoolExecutor(max_workers=6, thread_name_prefix='releases')
LOCK = threading.Lock()
CACHE = {}


def fetch(host, path):
    # A plain HTTPS connection will not follow redirects or add user credentials.
    conn = http.client.HTTPSConnection(host, timeout=3)
    try:
        conn.request('GET', path, headers={'User-Agent':'Mediabox', 'Accept':'application/json'})
        response = conn.getresponse()
        if response.status == 200:
            raw = response.read(LIMIT+1)
            if len(raw) <= LIMIT:
                obj = json.loads(raw)
                if isinstance(obj, dict):
                    return obj
    except (OSError, ValueError, RecursionError, http.client.HTTPException):
        pass
    finally:
        conn.close()
    return {}


def day(value):
    if isinstance(value, str):
        try:
            stamp = datetime.fromisoformat(value.replace('Z', '+00:00'))
            if stamp.tzinfo and stamp <= datetime.now(timezone.utc):
                return stamp.astimezone(timezone.utc).date().isoformat()
        except (ValueError, OverflowError):
            pass
    return ''


def unknown(name):
    repo, image = SOURCES[name]
    source = ('https://github.com/'+repo+'/releases' if repo else
              'https://hub.docker.com/r/'+image.split(':')[0]+'/tags')
    return dict(date='', kind='unknown', source=source, archived=ARCHIVED.get(name, False))


def lookup(name):
    result = unknown(name)
    repo, image = SOURCES[name]
    if name == 'plex':
        computer = fetch('plex.tv', '/api/downloads/5.json').get('computer')
        linux = computer.get('Linux') if isinstance(computer, dict) else None
        stamp = linux.get('release_date') if isinstance(linux, dict) else None
        if type(stamp) is int and 0 < stamp <= time.time():
            date = datetime.fromtimestamp(stamp, timezone.utc).date().isoformat()
            return dict(result, date=date, kind='release', source='https://www.plex.tv/media-server-downloads/')
    elif repo:
        data = fetch('api.github.com', '/repos/'+repo+'/releases/latest')
        date = day(data.get('published_at'))
        if date and not data.get('prerelease') and not data.get('draft'):
            return dict(result, date=date, kind='release')
    if image:
        repository, tag = image.split(':')
        namespace, project = repository.split('/')
        data = fetch('hub.docker.com', f'/v2/namespaces/{namespace}/repositories/{project}/tags/{tag}')
        date = day(data.get('tag_last_pushed')) or day(data.get('last_updated'))
        if date:
            return dict(result, date=date, kind='image',
                        source=f'https://hub.docker.com/r/{repository}/tags?name={tag}')
    return result


def refresh(name, check_archive):
    result = lookup(name)
    if check_archive:
        flag = fetch('api.github.com', '/repos/'+SOURCES[name][0]).get('archived')
        if isinstance(flag, bool):
            with LOCK:
                ARCHIVED[name] = result['archived'] = flag
    return result


def statuses(names):
    # Share in-flight requests across clients. A slow upstream cannot hold the
    # install lock or extend the HTTP wait beyond one short batch deadline.
    now = time.monotonic()
    with LOCK:
        # Reserve most of the anonymous API quota for releases. Rotate archive
        # checks when a large batch exceeds the optional metadata budget.
        budget = 16 - sum(t > now-3600 for t in ARCHIVE_CHECKS.values())
        for name in sorted(names, key=lambda n:ARCHIVE_CHECKS.get(n, -1)):
            if name not in CACHE or (CACHE[name][0] <= now and CACHE[name][1].done()):
                check = bool(SOURCES[name][0]) and budget > 0
                if check:
                    budget -= 1
                    ARCHIVE_CHECKS[name] = now
                CACHE[name] = (now + 86400, POOL.submit(refresh, name, check))
        requests = {name:CACHE[name][1] for name in names}
    done, _ = wait(requests.values(), timeout=5)
    return {name:task.result() if task in done and not task.exception() else unknown(name)
            for name,task in requests.items()}
