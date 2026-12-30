"""Optional local Jellyfin setup. Never retain a supplied password or token."""
import http.client
import json
import secrets
import time
from urllib.parse import urlencode
if __package__:
    from . import volumes
    from .settings import require
else:
    import volumes
    from settings import require

LIBRARIES = {
    'movies': ('Movies','movies','/media/movies'),
    'tv': ('TV Shows','tvshows','/media/tv'),
    'music': ('Music','music','/media/music'),
}


class Jellyfin:
    def __init__(self,host):
        self.host=host
        self.auth=('MediaBrowser Client="Mediabox", Device="Installer", Version="1.0", DeviceId="'
                   + secrets.token_hex(12)+'"')

    def request(self,path,body=None):
        conn=http.client.HTTPConnection(self.host,8096,timeout=15)
        try:
            headers={'Authorization':self.auth,'Content-Type':'application/json'}
            conn.request('POST' if body is not None else 'GET',path,
                         json.dumps(body) if body is not None else None,headers)
            reply=conn.getresponse()
            require(reply.status in (200,201,204),f'Jellyfin returned HTTP {reply.status}. '
                    'Check the server in your browser. Existing changes have been kept.')
            data=reply.read(1048577)
            require(len(data)<=1048576,'Jellyfin response was too large.')
            return json.loads(data) if data.strip() else None
        except (OSError,http.client.HTTPException,json.JSONDecodeError):
            raise ValueError('Jellyfin is not ready. Wait for startup and run setup again.') from None
        finally:
            conn.close()

    def ready(self):
        for attempt in range(25):
            try:
                data=self.request('/System/Info/Public')
                require(isinstance(data,dict) and isinstance(data.get('StartupWizardCompleted'),bool),
                        'Unrecognized server response. Finish setup in Jellyfin.')
                return data['StartupWizardCompleted']
            except ValueError:
                if attempt==24:
                    raise
                time.sleep(1)

    def create(self,name,password,folders,local_only=False,extra=None):
        require(name and name.isprintable() and password and password.strip() and password.isprintable(),
                'Choose an account name and a nonempty password.')
        require(set(folders)<=LIBRARIES.keys(),'Unknown Jellyfin library.')
        require(self.request('/System/Info/Public').get('StartupWizardCompleted') is False,
                'Jellyfin is already configured. Existing accounts were left untouched.')
        self.request('/Startup/Configuration')
        self.request('/Startup/User')
        self.request('/Startup/User',{'Name':name,'Password':password})
        self.request('/Startup/Complete',{})
        login=self.request('/Users/AuthenticateByName',{'Username':name,'Pw':password})
        require(isinstance(login,dict) and login.get('AccessToken'),'Sign in to Jellyfin to finish.')
        original=self.auth
        self.auth+=', Token="'+login['AccessToken']+'"'
        try:
            for key in dict.fromkeys(folders):
                label,kind,path=LIBRARIES[key]
                paths=volumes.numbered_paths(path, (extra or {}).get(key,0))
                params=urlencode(dict(name=label,collectionType=kind,paths=paths,refreshLibrary='true'),doseq=True)
                options={'EnableRealtimeMonitor':True}
                if local_only:
                    types={'movies':('Movie',),'tv':('Series','Season','Episode'),
                           'music':('MusicArtist','MusicAlbum','Audio')}
                    options.update(EnableInternetProviders=False,TypeOptions=[
                        {'Type':item,'MetadataFetchers':[],'ImageFetchers':[]} for item in types[key]])
                self.request('/Library/VirtualFolders?'+params, {'LibraryOptions':options})
                print(f'Added {label} at {path}.')
        finally:
            try:
                self.request('/Sessions/Logout',{})
            except ValueError:
                print('Check the installer session in Jellyfin Devices.')
            self.auth=original
        print(f'Jellyfin is ready. Sign in at http://{self.host}:8096 and allow time for the first scan.')


# One first action for each enabled app. Keep authentication with its owner.
TIPS = {
    'syncthing': 'Sign in as admin with your setup password. Pair a trusted device and share a test folder under /var/syncthing/Sync.',
    'calibre-web-automated': 'Sign in locally as admin with admin123 and change the password. Put copies in /cwa-book-ingest. Processing removes those copies.',
    'mealie': 'Sign in locally with changeme@example.com and MyPassword. Change both before adding recipes.',
    'paperless-office': 'Open Paperless-ngx and upload a test Office document. Check the searchable text and PDF preview.',
    'tracearr': 'Create your account, then connect each player you want to monitor.',
    'dispatcharr': 'Add an authorized M3U source and program guide, then connect the tuner to your player.',
    'unpackerr': 'Sign in and add the address and API key of each library manager that uses your downloads.',
    'gluetun': 'Verify the VPN connection before queuing downloads. Open the protected qBittorrent web interface.',
    'scrutiny': 'Review monitored disks and configure alerts. Only disks selected in Settings are passed through.',
    'gotify': 'Sign in as admin with the password you chose. Create an application token for each alert source.',
    'tailscale': 'Check the device in your tailnet. Use the device HTTPS address and the selected service port.',
    'filebrowser-quantum': 'Sign in as admin with your chosen password. Only the dedicated shared folder is available.',
    'immich': 'Create the first administrator and connect your phone. Back up original photos off this server too.',
    'paperless': 'Create the administrator, then upload a document to check text recognition.',
    'jellyfin':'Check Movies at /media/movies, TV at /media/tv and Music at /media/music.',
    'plex':'Sign in, claim the server and add /data/movies, /data/tvshows or /data/music.',
    'emby':'Create the administrator and add /data/movies, /data/tvshows or /data/music.',
    'navidrome':'Create the first account and check the scan of /music.',
    'audiobookshelf':'Add /audiobooks and /podcasts as separate libraries.',
    'komga':'Create a library for /data and check the first scan.',
    'tunarr':'Connect your player, then build one test channel.',
    'sonarr':'Set up sign-in and choose /tv for the series root.',
    'radarr':'Set up sign-in and choose /movies for the movie root.',
    'prowlarr':'Secure your account, then add and test a search provider under Indexers.',
    'sabnzbd':'Finish the setup wizard and test your Usenet provider under Servers.',
    'nzbget':'Set a unique web password and test your Usenet provider.',
    'delugevpn':'Set a web password and verify VPN routing before transfers.',
    'qbittorrentvpn':'Set a permanent web password and verify VPN routing before transfers.',
    'autobrr':'Set up sign-in, connect a downloader and review filters before enabling them.',
    'bazarr':'Connect your library managers and choose subtitle languages.',
    'byparr':'Check the local API on port 8192. There is no account wizard.',
    'cleanuparr':'Review removal rules with a test queue before enabling automatic cleanup.',
    'couchpotato':'Review the existing database and confirm /movies before enabling imports.',
    'dozzle':'Review container logs on the host and keep them private.',
    'duplicati':'Enable sharing in Backup settings and run a stack backup. In Duplicati, back up /mediabox/latest to an encrypted destination off this server. Test a restore.',
    'filebrowser':'Secure the first account and check the shared folder at /data/mediabox.',
    'fileflows':'Start with a copy of one file under /media before processing a library.',
    'flaresolverr':'Check the local service status on port 8191.',
    'glances':'Open the server-only page to check current resource usage.',
    'headphones':'Check /music and /data/completed before enabling imports.',
    'jackett':'Set an administrator password before configuring an indexer.',
    'jellyseerr':'Verify existing request history and library mappings before enabling requests.',
    'lidarr':'Select /music, then configure indexers and a downloader.',
    'maintainerr':'Connect the media library and review rules on a test collection first.',
    'metube':'Use an authorized test clip and check the output at /downloads.',
    'minio':'Use the Silo console as minio with your chosen password. Verify separate storage.',
    'netdata':'Check the server-only resource charts before adding alerts.',
    'nzbhydra2':'Protect access and test one indexer before linking other apps.',
    'ombi':'Connect the player, then test a request with a separate user.',
    'overseerr':'Check existing Plex libraries and request history before enabling requests.',
    'portainer':'Create a strong administrator account and verify the local Docker environment.',
    'profilarr':'Connect Sonarr or Radarr and review the quality profile changes before syncing.',
    'requestrr':'Connect your request service and test in a private channel.',
    'seerr':'Select the player and libraries, then choose manager profiles and request permissions.',
    'sickchill':'Check /tv and /data/completed before enabling imports.',
    'speedtest':'Set up sign-in and choose a schedule that suits your bandwidth.',
    'sqlitebrowser':'Sign in as mediabox and open a database copy under /copies.',
    'tautulli':'Sign into Plex and verify this server appears in activity.',
    'tdarr':'Choose a test library and review the cache path before starting jobs.',
    'tdarr-node':'Confirm this worker appears as connected in Tdarr.',
    'tubesync':'Configure an authorized source and verify its output under /downloads.',
    'uptimekuma':'Create the first account and add your first monitor.',
    'watchstate':'Create an account, back up watch history and match users. Test one-way sync first.',
    'watchtower':'Use Settings → Update stack for pinned Mediabox images. Watchtower has admin access to Docker.',
    'wizarr':'Verify the player connection and review permissions before sharing invites.',
}


def setup_tip(name, env):
    """Give the operator paths inside this application, never host storage paths."""
    if name in volumes.PLAYERS:
        intro = {'plex':'Sign in and claim the server. ', 'emby':'Sign in as administrator. ',
                 'jellyfin':'Sign in as administrator. '}[name]
        paths = volumes.player_paths(env, name)
        if not paths:
            return intro + 'Enable a library in Storage before scanning media.'
        return intro + 'Add and scan your media folders using ' + ', '.join(paths) + '.'
    if name in volumes.MANAGERS:
        path = volumes.manager_path(env, volumes.MANAGERS[name])
        if name == 'lidarr':
            return f'Choose {path} as the music root, then configure indexers and a download client manually.'
        kind = 'series' if name == 'sonarr' else 'movie'
        return f'Set up sign-in and choose {path} as the {kind} root.'
    selected = set(env.get('MEDIABOX_SERVICES','').split())
    if name in ('seerr','bazarr'):
        managers = ' and '.join(f'{app}:{port}' for app,port in (('sonarr',8989),('radarr',7878))
                                if app in selected) or 'your library managers'
        if name=='bazarr':
            return f'Connect {managers}, then choose subtitle providers and languages.'
        players = ' or '.join(f'{app}:{port}' for app,port in (('plex',32400),('jellyfin',8096),('emby',8096))
                               if app in selected) or 'your media server'
        return (f'Sign in and select {players} and your libraries. Connect {managers}, '
                'then choose quality profiles and request permissions.')
    if name in volumes.SYNC_PAIR and volumes.SYNC_PAIR <= selected:
        if name=='syncthing':
            return ('Sign in as admin with your setup password. Pair a trusted device and share '
                    '/var/syncthing/Shared. FileBrowser edits and deletions sync to paired devices.')
        return ('Sign in as admin with your setup password. Shared opens the Syncthing folder. '
                'Changes and deletions there can reach every paired device.')
    tip = TIPS.get(name, '')
    if name in volumes.CLIENTS or name == 'gluetun':
        root = volumes.queue_root(env)
        return f'{tip} Set completed downloads to {root}/completed and temporary files to {root}/incomplete.'
    if name in {'headphones','sickchill','couchpotato'}:
        library = {'headphones':'/music', 'sickchill':'/tv', 'couchpotato':'/movies'}[name]
        return f'Check {library} and {volumes.queue_root(env)}/completed before enabling imports.'
    return tip
