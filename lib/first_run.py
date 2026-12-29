"""Optional local Jellyfin setup. Never retain a supplied password or token."""
import getpass
import http.client
import json
import secrets
import time
from urllib.parse import urlencode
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

    def create(self,name,password,folders):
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
                params=urlencode(dict(name=label,collectionType=kind,paths=path,refreshLibrary='true'))
                self.request('/Library/VirtualFolders?'+params, {'LibraryOptions':{
                    'EnableRealtimeMonitor':True}})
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
    for folder in folders:
        print('Library',*LIBRARIES[folder][::2])
    print('Use a unique password. Mediabox does not save it. Press Ctrl+C to cancel.')
    password=getpass.getpass('New Jellyfin password: ')
    require(password and password==getpass.getpass('Confirm password: '),
            'Passwords must match. No account was created.')
    if ask('Create the account and finish the Jellyfin wizard? [y/N]').lower() in ('yes','y'):
        api.create(name,password,folders)
