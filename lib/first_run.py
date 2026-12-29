"""Optional local Jellyfin setup. Never retain a supplied password or token."""
import getpass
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


def guide(host,pick,ask):
    api=Jellyfin(host)
    print('Checking Jellyfin startup…',flush=True)
    if api.ready():
        print('Jellyfin is already set up. Manage libraries and existing accounts in the player.')
        return
    if pick('New Jellyfin server · create its first administrator?',{
            'create':'Create the first account and add libraries',
            'browser':'Use the browser instead (also for partially set up servers)'})!='create':
        return
    name=ask('Jellyfin administrator name','admin')
    choice=pick('Which folders should Jellyfin scan?',{
        'video':'Movies and TV','all':'Movies, TV and music','movies':'Movies only',
        'tv':'TV only','music':'Music only','later':'Add libraries later in the browser'})
    folders={'video':['movies','tv'],'all':list(LIBRARIES),'later':[]}.get(choice,[choice])
    local_only=bool(folders) and pick('Where should Jellyfin get artwork and descriptions?',{
        'auto':'Use Jellyfin defaults, including online providers',
        'local':'Use local metadata and artwork in these libraries'})=='local'
    for folder in folders:
        print('Library',*LIBRARIES[folder][::2])
    print('Use a unique password. Mediabox does not save it. Press Ctrl+C to cancel.')
    password=getpass.getpass('New Jellyfin password: ')
    require(password and password==getpass.getpass('Confirm password: '),
            'Passwords must match. No account was created.')
    if ask('Create the account and finish the Jellyfin wizard? [y/N]').lower() in ('yes','y'):
        api.create(name,password,folders,local_only)


# One first action for each enabled app. Keep authentication with its owner.
TIPS = {
    'jellyfin':'Check Movies at /media/movies, TV at /media/tv and Music at /media/music.',
    'plex':'Sign in, claim the server and add /data/movies, /data/tvshows or /data/music.',
    'emby':'Create the administrator and add /data/movies, /data/tvshows or /data/music.',
    'navidrome':'Create the first account and check the scan of /music.',
    'audiobookshelf':'Add /audiobooks and /podcasts as separate libraries.',
    'komga':'Create a library for /data and check the first scan.',
    'tunarr':'Connect your player, then build one test channel.',
    'sonarr':'Set up sign-in and choose /tv for the series root.',
    'radarr':'Set up sign-in and choose /movies for the movie root.',
    'prowlarr':'Set up sign-in and test one indexer before syncing apps.',
    'sabnzbd':'Finish the browser wizard and test your Usenet server.',
    'nzbget':'Set a unique web password and test your Usenet server.',
    'delugevpn':'Set a web password and verify VPN routing before transfers.',
    'qbittorrentvpn':'Set a permanent web password and verify VPN routing before transfers.',
    'autobrr':'Set up sign-in, connect a downloader and review filters before enabling them.',
    'bazarr':'Connect your library managers and choose subtitle languages.',
    'byparr':'Check the local API on port 8192. There is no account wizard.',
    'cleanuparr':'Review removal rules with a test queue before enabling automatic cleanup.',
    'couchpotato':'Review the existing database and confirm /movies before enabling imports.',
    'dashy':'Check the generated links and keep credentials out of dashboard files.',
    'dozzle':'Review container logs on the host and keep them private.',
    'duplicati':'Choose /source, set an independent backup destination and test a restore.',
    'filebrowser':'Secure the first account and check the shared folder at /data/mediabox.',
    'fileflows':'Start with a copy of one file under /media before processing a library.',
    'flaresolverr':'Check the local service status on port 8191.',
    'glances':'Open the server-only page to check current resource usage.',
    'headphones':'Check /music and /data/completed before enabling imports.',
    'homer':'Verify generated links and keep credentials out of dashboard files.',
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
    'requestrr':'Connect your request service and test in a private channel.',
    'seerr':'Select the player and libraries, then choose manager profiles and request permissions.',
    'sickchill':'Check /tv and /data/completed before enabling imports.',
    'speedtest':'Set up sign-in and choose a schedule that suits your bandwidth.',
    'sqlitebrowser':'Sign in as mediabox and open a database copy under /copies.',
    'tautulli':'Sign into Plex and verify this server appears in activity.',
    'tdarr':'Choose a test library and review the cache path before starting jobs.',
    'tdarr-node':'Confirm this worker appears as connected in Tdarr.',
    'tubesync':'Configure an authorized source and verify its output under /downloads.',
    'uptimekuma':'Create the first account and add a monitor for your player.',
    'watchtower':'Check Watchtower logs for available updates. Install updates manually.',
    'wizarr':'Verify the player connection and review permissions before sharing invites.',
}


def setup_tip(name, env):
    """Give the operator paths inside this application, never host storage paths."""
    if name in volumes.PLAYERS:
        intro = {'plex':'Sign in and claim the server. ', 'emby':'Create the administrator account. ',
                 'jellyfin':''}[name]
        paths = volumes.player_paths(env, name)
        if not paths:
            return intro + 'Enable a library in Storage before scanning media.'
        return intro + 'Choose library folders in the player from ' + ', '.join(paths) + '.'
    if name in volumes.MANAGERS:
        path = volumes.manager_path(env, volumes.MANAGERS[name])
        if name == 'lidarr':
            return f'Choose {path} as the music root, then configure indexers and a download client manually.'
        kind = 'series' if name == 'sonarr' else 'movie'
        return f'Set up sign-in and choose {path} as the {kind} root.'
    tip = TIPS.get(name, '')
    if name in volumes.CLIENTS:
        root = volumes.queue_root(env)
        return f'{tip} Set completed downloads to {root}/completed and temporary files to {root}/incomplete.'
    if name in {'headphones','sickchill','couchpotato'}:
        library = {'headphones':'/music', 'sickchill':'/tv', 'couchpotato':'/movies'}[name]
        return f'Check {library} and {volumes.queue_root(env)}/completed before enabling imports.'
    return tip
