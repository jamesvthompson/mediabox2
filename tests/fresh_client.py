"""Verify access, seeking and decoded video from outside the guest OS."""
import http.client
import json
import subprocess
import sys
import time

auth='MediaBrowser Client="Mediabox", Device="Outside VM", DeviceId="ci-external", Version="1.0"'


def call(path,body=None,partial=False):
    con=http.client.HTTPConnection('127.0.0.1',18096,timeout=30)
    try:
        headers={'Authorization':auth,'Content-Type':'application/json'}
        if partial:
            headers['Range']='bytes=100-199'
        con.request('POST' if body is not None else 'GET',path,
                    json.dumps(body) if body is not None else None,headers)
        response=con.getresponse()
        assert response.status==(206 if partial else 200),(path,response.status)
        return response.read(1024*1024)
    finally:
        con.close()


# Probe an unauthenticated endpoint first. Never retry an account password.
for attempt in range(30):
    try:
        if json.loads(call('/System/Info/Public'))['StartupWizardCompleted']:
            break
    except (OSError,http.client.HTTPException,AssertionError):
        pass
    time.sleep(1)
else:
    raise TimeoutError('Player unavailable through the forwarded port after backup')
login=json.loads(call('/Users/AuthenticateByName',{'Username':'MediaboxFixture','Pw':sys.stdin.read().strip()}))
auth+=', Token="'+login['AccessToken']+'"'
items=json.loads(call('/Items?Recursive=true&IncludeItemTypes=Movie&UserId='+login['User']['Id']))['Items']
path='/Videos/'+items[0]['Id']+'/stream.mp4?Static=true'
clip=call(path)
assert len(clip)>1000 and call(path,partial=True)==clip[100:200]
decoded=subprocess.check_output(['ffmpeg','-xerror','-v','error','-i','pipe:0','-an',
                                 '-pix_fmt','rgb24','-f','rawvideo','pipe:1'],input=clip,timeout=20)
assert len(decoded)==320*180*3*50 and decoded[2]>230 and max(decoded[0:2])<20
print('Client outside VM authenticated, read a byte range and decoded all 50 video frames')
