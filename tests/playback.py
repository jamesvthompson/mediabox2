"""Exercise the real terminal wizard and stream synthetic media on disposable CI hosts."""
import http.client
import json
import os
from pathlib import Path
import pty
import secrets
import select
import signal
import subprocess
import time


def wizard(root, password):
    pid, fd = pty.fork()
    if not pid:
        os.chdir(root.parent)
        os.environ['TERM']='dumb'
        os.execv(str(root/'mediabox.sh'), ['mediabox.sh','setup'])
    prompts=[(' › ','create'),(' › ','MediaboxFixture'),(' › ','movies'),(' › ','local'),
             ('New Jellyfin password: ',password),('Confirm password: ',password),(' › ','y')]
    transcript=b''
    pending=b''
    step=0
    deadline=time.monotonic()+90
    status=None
    try:
        while time.monotonic()<deadline:
            if not select.select([fd],[],[],1)[0]:
                continue
            try:
                data=os.read(fd,8192)
            except OSError:
                break
            if not data:
                break
            transcript+=data
            pending+=data
            if step<len(prompts) and prompts[step][0].encode() in pending:
                os.write(fd,(prompts[step][1]+'\n').encode())
                pending=b''
                step+=1
        else:
            raise TimeoutError(f'Setup timed out at step {step}')
        _,status=os.waitpid(pid,0)
        assert password.encode() not in transcript, 'Terminal echoed a password'
        assert status==0 and step==len(prompts) and b'Added Movies' in transcript, (
            step,transcript.decode(errors='replace')[-800:])
    finally:
        os.close(fd)
        if status is None:
            try:
                os.kill(pid,signal.SIGKILL)
            except ProcessLookupError:
                pass
            os.waitpid(pid,0)


def check_playback(host,cid,movies,root,after_reboot=False,save_for_reboot=False):
    marker=root/'.ci-playback'
    movie=Path(movies)/'Mediabox Fixture (2026).mp4'
    if after_reboot:
        password=marker.read_text()
        marker.unlink()
        clip=movie.read_bytes()
    else:
        clip = subprocess.check_output([
            'docker','exec',cid,'/usr/lib/jellyfin-ffmpeg/ffmpeg','-v','error','-f','lavfi',
            '-i','color=c=blue:s=320x180:d=2','-an','-c:v','libx264','-preset','ultrafast',
            '-pix_fmt','yuv420p','-movflags','frag_keyframe+empty_moov','-f','mp4','pipe:1'])
        assert len(clip)>1000
        movie.write_bytes(clip)
        password=secrets.token_urlsafe(32)
        wizard(root,password)
        if save_for_reboot:
            with os.fdopen(os.open(marker,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),'w') as f:
                f.write(password)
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
    assert info['StartupWizardCompleted']
    login=request('/Users/AuthenticateByName',{'Username':'MediaboxFixture','Pw':password})
    auth+=', Token="'+login['AccessToken']+'"'
    uid=login['User']['Id']
    libraries=request('/Library/VirtualFolders')
    assert any('/media/movies' in row['Locations'] for row in libraries)
    if not after_reboot:
        request('/Library/Refresh',{})
    for _ in range(60):
        items=request('/Items?Recursive=true&IncludeItemTypes=Movie&UserId='+uid)['Items']
        if items:
            data=request('/Videos/'+items[0]['Id']+'/stream.mp4?Static=true',stream=True)
            assert data==clip
            print('Jellyfin login, indexing and byte-identical direct stream passed', flush=True)
            return
        time.sleep(2)
    raise TimeoutError('Synthetic test clip never appeared in library')
