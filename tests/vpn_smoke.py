"""Offline checks only, called by catalog_smoke on a fresh hosted VM."""
import json
import secrets
import subprocess
import time

import engine
import settings


def offline_client(app, image, port, docker):
    """Exercise only the client UI on loopback, in a separate container without a NIC."""
    # The full VPN supervisor expects network interfaces. Run the packaged web
    # process (or qBittorrent's bundled client launcher) in an independent sandbox.
    command = (['/usr/bin/deluge-web','-d','-c','/config'] if app == 'delugevpn'
               else ['/bin/bash','/home/nobody/watchdog.sh'])
    cid = docker('run','-d','--network','none','--user','nobody',
                 '--tmpfs','/config:mode=1777','-e','HOME=/tmp','-e',f'WEBUI_PORT={port}',
                 '-e','VPN_ENABLED=no','-e','ENABLE_PRIVOXY=no','-e','VPN_DEVICE_TYPE=lo',
                 '--entrypoint',command[0],image,*command[1:])
    try:
        state = json.loads(docker('inspect',cid))[0]
        assert state['HostConfig']['NetworkMode']=='none' and not state['HostConfig']['PortBindings']
        import vpncheck
        vpncheck.assert_isolated_fixture(cid)
        for attempt in range(2):
            if attempt:
                docker('restart',cid)
            deadline=time.monotonic()+60
            while time.monotonic()<deadline:
                p=subprocess.run(['docker','exec',cid,'curl','-s','-o','/dev/null','-w','%{http_code}',
                                  '--max-time','3',f'http://127.0.0.1:{port}/'],
                                 text=True,capture_output=True,timeout=8)
                if p.returncode==0 and p.stdout in ('200','301','302','303','307','401'):
                    print("OFFLINE",app,"HTTP",p.stdout,"after",('restart' if attempt else 'startup'))
                    break
                time.sleep(2)
            else:
                status=docker('inspect','--format','{{.State.Status}} {{.State.ExitCode}}',cid)
                raise TimeoutError(f'{app} failed isolated loopback. Container {status}, curl {p.returncode}')
    finally:
        docker('rm','-f','-v',cid)


def vpn(app, apps, root, docker, running):
    # No credentials, public VPN endpoint or real tunnel. Keep the client isolated.
    p = subprocess.run([str(root/'mediabox.sh'),'install',app,'--yes'],stdin=subprocess.DEVNULL,
                       capture_output=True,text=True,timeout=60)
    assert p.returncode and 'PIA' in p.stderr and not running() and not (root/'.env').exists()
    ip, network = next(iter(settings.addresses().items()))
    env = settings.defaults(root, ip, network)
    env.update(MEDIABOX_SERVICES=app, PIAUNAME='fixture', PIAPASS=secrets.token_hex(18))
    stack = engine.Stack(env,apps)
    model = stack.model()
    assert model[app]['environment']['VPN_ENABLED'] == 'yes'
    stack.lock_images(model, root/'.fixture.json')
    engine.prepare_paths(model,env)
    offline = root/'.offline.json'
    offline.write_text(json.dumps({'networks':{'default':{'internal':True}}}))
    stack.files.append(offline)
    stack.call('up','-d')
    time.sleep(8)
    data = json.loads(docker('inspect',running()[app]))[0]
    assert data['State']['StartedAt'].startswith('20')
    assert data['RestartCount'] or not data['State']['Running'], 'Expected rejection without profile'
    print('VPN guard',app,'did not remain up without a provider profile',data['State']['Status'])
    stack.call('down')
    offline_client(app, data['Image'], apps[app]['port'], docker)
    print('LIMITED',app,'credential refusal and client-only startup/restart. No live tunnel.')
