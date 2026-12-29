"""Drive the downloaded installer on the clean VM through its normal text prompts."""
import os
import pty
import select
import signal
import sys
import time

prompts = [
    ('Continue with these host changes? [y/N] ', 'y'),
    ('How will you use this server?', 'essential'),
    ('Choose a player', 'jellyfin'),
    ('Where is your media?', 'disk'),
    ('Choose a mounted library drive', '/mnt/media-test'),
    ('Full path to the library parent folder', ''),
    ('Apply this plan?', 'y'),
    ('Apps installed. Finish setting them up?', 'later'),
]
pid, master = pty.fork()
if not pid:
    os.environ['TERM'] = 'dumb'
    os.environ['LANG'] = 'C.UTF-8'
    os.execvp('bash', ['bash','bootstrap.sh','--revision',sys.argv[1]])

pending = b''
deadline = time.monotonic() + 960
step = 0
status = None
try:
    while time.monotonic() < deadline:
        if not select.select([master],[],[],2)[0]:
            continue
        try:
            data = os.read(master,8192)
        except OSError:
            break
        if not data:
            break
        pending = (pending+data)[-6000:]
        if step < len(prompts):
            prompt, answer = prompts[step]
            if step and ' › '.encode() not in pending:
                continue
            if prompt.encode() not in pending:
                if step:
                    raise AssertionError(f'Unexpected menu before {prompt}: {pending[-500:]!r}')
                continue
            print('Answered',prompt,answer,flush=True)
            os.write(master,(answer+'\n').encode())
            pending=b''
            step+=1
    else:
        raise TimeoutError(f'Installer stalled at {step}: {pending[-500:]!r}')
    _,status=os.waitpid(pid,0)
    assert status == 0 and step == len(prompts), (status,step,pending[-1000:])
    print('Interactive installation complete')
finally:
    os.close(master)
    if status is None:
        try:
            os.kill(pid,signal.SIGKILL)
        except ProcessLookupError:
            pass
        os.waitpid(pid,0)
