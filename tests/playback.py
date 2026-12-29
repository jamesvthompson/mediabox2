"""First-run & direct play on a new, throwaway CI server with synthetic media."""
import http.client
import json
import secrets
import subprocess
import time
from pathlib import Path


def check_playback(host, cid, movies):
    # The official image already contains ffmpeg. No external media or audio.
    clip = subprocess.check_output([
        'docker','exec',cid,'/usr/lib/jellyfin-ffmpeg/ffmpeg','-v','error','-f','lavfi',
        '-i','color=c=blue:s=320x180:d=2','-an','-c:v','libx264','-preset','ultrafast',
        '-pix_fmt','yuv420p','-movflags','frag_keyframe+empty_moov','-f','mp4','pipe:1'])
    assert len(clip)>1000
    (Path(movies)/'Mediabox Fixture (2026).mp4').write_bytes(clip)
    auth = 'MediaBrowser Client="Mediabox", Device="CI", DeviceId="mediabox-ci", Version="1.0"'

    def request(path, body=None, stream=False):
        conn=http.client.HTTPConnection(host,8096,timeout=20)
        try:
            conn.request('GET' if body is None else 'POST',path,
                         json.dumps(body) if body is not None else None,
                         {'Authorization':auth,'Content-Type':'application/json'})
            response=conn.getresponse()
            assert response.status in (200,204,206), (path,response.status)
            data=response.read()
            if stream:
                return data
            return json.loads(data) if data else None
        finally:
            conn.close()

    info=request('/System/Info/Public')
    print('Testing Jellyfin',info['Version'],flush=True)
    assert not info['StartupWizardCompleted']
    password=secrets.token_urlsafe(32)
    if tuple(map(int,info['Version'].split('.')[:2])) >= (10,12):
        request('/Users/Create',{'Username':'MediaboxFixture','Password':password,
                'Policy':{'IsAdministrator':True,'EnableAllFolders':True,'EnableMediaPlayback':True}})
    else:
        request('/Startup/Configuration')
        request('/Startup/User')
        request('/Startup/User',{'Name':'MediaboxFixture','Password':password})
        request('/Startup/Complete',{})
    login=request('/Users/AuthenticateByName',{'Username':'MediaboxFixture','Pw':password})
    auth+=', Token="'+login['AccessToken']+'"'
    uid=login['User']['Id']
    request('/Library/VirtualFolders?name=Fixtures&collectionType=movies&paths=%2Fmedia%2Fmovies&refreshLibrary=true',
            {'LibraryOptions': {'EnableInternetProviders':False,'EnableRealtimeMonitor':False,
                                'TypeOptions':[{'Type':'Movie','MetadataFetchers':[],'ImageFetchers':[]}]}})
    for _ in range(45):
        items=request('/Items?Recursive=true&IncludeItemTypes=Movie&UserId='+uid)['Items']
        if items:
            data=request('/Videos/'+items[0]['Id']+'/stream.mp4?Static=true',stream=True)
            assert data==clip
            print('Jellyfin first-run, indexing and byte-identical direct stream passed', flush=True)
            return
        time.sleep(2)
    raise TimeoutError('Synthetic test clip never appeared in library')

