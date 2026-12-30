"""Two disposable Ubuntu machines. Only encrypted test data crosses the VM boundary."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile
import sys

from web_guest import Manager, ROOT, wait_for

HOME = Path.home()
DATA = ROOT/'appdata'
VAULT = HOME/'vault'
IMAGE = 'lscr.io/linuxserver/duplicati'
MARKER = 'original app database directory'
KEY = HOME/'.recovery-test-key'


def docker(*args, **kwargs):
    return subprocess.check_output(['sudo', '-n', 'docker', *args], text=True, timeout=420, **kwargs).strip()


def duplicate(image, command, mount, *options):
    # No network or local Duplicati database. Only the ephemeral key is passed on stdin.
    docker('run','--rm','-i','--network','none','--user',f'{os.getuid()}:{os.getgid()}',
           '--tmpfs','/run/duplicati-temp:rw,mode=1777','--tmpfs','/config:rw,mode=1777',
           '-e','HOME=/tmp','-e','XDG_CONFIG_HOME=/tmp','-v',f'{VAULT}:/vault','-v',mount,
           '--entrypoint','/bin/sh', image, '-ec',
           'read -r key && exec /app/duplicati/duplicati-cli "$@" --passphrase="$key"',
           'duplicati-cli',command,'file:///vault',*options,'--dbpath=/tmp/temporary.sqlite',
           input=KEY.read_text().strip()+'\n')


def disks(role):
    # Create only new sparse files. Never use pre-existing devices or data.
    name = 'old' if role=='source' else 'new'
    members = [f'/mnt/{name}-{i}' for i in (1,2)]
    pool = f'/mnt/{name}-pool'
    for index, mount in enumerate(members,1):
        image = HOME/f'disk-{index}.img'
        with image.open('xb') as f:
            f.truncate(256*1024**2)
        subprocess.run(['mkfs.ext4','-q',image],check=True)
        subprocess.run(['sudo','-n','mkdir',mount],check=True)
        subprocess.run(['sudo','-n','mount','-o','loop',image,mount],check=True)
        subprocess.run(['sudo','-n','chown',f'{os.getuid()}:{os.getgid()}',mount],check=True)
        # Media is restored independently of the application backup.
        track=Path(mount)/f'track-{index}.txt'
        track.write_text(f'library {index}')
        track.chmod(0o644)
    subprocess.run(['sudo','-n','mkdir',pool],check=True)
    subprocess.run(['sudo','-n','mergerfs','-o','allow_other,use_ino,minfreespace=1M',
                    ':'.join(members),pool],check=True)
    assert all(Path(p).is_mount() for p in [pool,*members])
    assert len({Path(p).stat().st_dev for p in [pool,*members]})==3
    return pool, members


def confirm(api, pool, members):
    state=api.state()
    assert state['installed'] and not state['issues']
    assert set(state['config']['services'])=={'navidrome','duplicati'}
    assert state['config']['paths']['MUSICDIR']==pool and state['config']['members']=={pool:members}
    assert set(json.loads((DATA/'.mounts.json').read_text())) == {pool,*members}
    def available():
        conn=http.client.HTTPConnection(api.host,4533,timeout=4)
        try:
            conn.request('GET','/ping')
            return conn.getresponse().status==200
        finally:
            conn.close()
    wait_for(available,'Navidrome')
    with tempfile.TemporaryDirectory() as tmp:
        for index in (1,2):
            name=f'track-{index}.txt'
            docker('cp',f'my-stack-navidrome-1:/music/{name}',tmp)
            assert (Path(tmp)/name).read_text()==f'library {index}'
    api.job('action',dict(action='storage-check'))


def create(api, pool, members):
    cfg=api.state()['config']
    cfg.update(services=['navidrome','duplicati'])
    cfg['paths']['MUSICDIR']=pool
    request=dict(config=cfg,secrets={'DUPLICATI_PASS':secrets.token_hex(24)})
    assert 'member' in api.request('plan',request,expected=(400,))['error'].lower()
    cfg['members']={pool:members}
    plan=api.request('plan',request)
    api.job('apply',dict(id=plan['id']))
    confirm(api,pool,members)
    (DATA/'navidrome/recovery-marker').write_text(MARKER)
    api.job('action',dict(action='backup-policy',frequency='off',time='03:00',export=True))
    api.job('action',dict(action='backup'))
    saved=api.state()['backupPolicy']['published']
    assert saved and docker('exec','my-stack-duplicati-1','cat','/mediabox/latest/snapshot-id.txt')==saved
    VAULT.mkdir()
    image=json.loads((DATA/'.images.json').read_text())['services']['duplicati']['image']
    duplicate(image,'backup',f'{DATA}/.backup-export:/mediabox:ro','/mediabox/latest/','--encryption-module=aes')
    assert list(VAULT.iterdir()) and all(p.suffix=='.aes' for p in VAULT.iterdir())
    (HOME/'expected').write_text(hashlib.sha256((DATA/'.images.json').read_bytes()).hexdigest())
    api.job('action',dict(action='stop'))
    print('Verified a two-member mergerfs library and encrypted a verified stack export on the source VM')


def recover(api, pool, members):
    assert not api.state()['installed'] and not (DATA/'navidrome').exists()
    output=HOME/'restored'
    output.mkdir()
    duplicate(IMAGE,'restore',f'{output}:/restored','*','--restore-path=/restored',
              '--restore-permissions=true','--no-local-db=true')
    manifest, = output.rglob('manifest.json')
    snapshot=(manifest.parent/'snapshot-id.txt').read_text().strip()
    assert re.fullmatch(r"[0-9]{8}-[0-9]{6}-[a-z0-9_]{8}",snapshot)
    (DATA/'backups').mkdir(exist_ok=True)
    manifest.parent.rename(DATA/'backups'/snapshot)
    info=api.request('recovery?snapshot='+snapshot)
    assert set(info['folders']) == {'/mnt/old-pool','/mnt/old-1','/mnt/old-2'}
    mapping={p:p.replace('/mnt/old-','/mnt/new-') for p in info['folders']}
    request=dict(action='recover',snapshot=snapshot,digest=info['digest'],folders=mapping)
    assert 'confirm' in api.job('action',request,failure=True).lower()
    assert not (DATA/'navidrome').exists()
    api.job('action',dict(request,confirmed=True))
    confirm(api,pool,members)
    assert (DATA/'navidrome/recovery-marker').read_text()==MARKER
    assert hashlib.sha256((DATA/'.images.json').read_bytes()).hexdigest()==(HOME/'expected').read_text()
    assert not api.state()['backupPolicy']['export']
    print('Recovered the original locked images and application data on a second clean VM with new pool paths')
    api.job('action',dict(action='stop'))
    subprocess.run(['sudo','-n','umount',members[1]],check=True)
    failed=api.job('action',dict(action='start'),failure=True)
    assert 'member' in failed.lower() and not list(Path(members[1]).iterdir())
    assert not docker('ps','-q','--filter','label=com.docker.compose.project=my-stack')
    print('Missing pool member stopped startup without writing to the underlying directory')


if __name__=='__main__':
    assert len(sys.argv)==2 and sys.argv[1] in ('source','target')
    assert os.getuid()!=0 and os.environ.get('MB_FRESH_GUEST')=='1'
    assert Path('/var/lib/cloud/data/instance-id').read_text().strip()=='mediabox-web-test'
    assert not ROOT.exists() and KEY.is_file()
    os.umask(0o077)
    role=sys.argv[1]
    pool,members=disks(role)
    subprocess.run(['bash','install.sh','--accept-host-setup','--revision',os.environ['GITHUB_SHA'],
                    '--storage',pool,'--storage',members[0],'--storage',members[1]],
                   stdout=subprocess.DEVNULL,check=True)
    api=Manager()
    api.request('pair',dict(code=(ROOT/'web/pairing').read_text().strip(),password=secrets.token_urlsafe(24)))
    (create if role=='source' else recover)(api,pool,members)
