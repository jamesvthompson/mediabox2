"""Read-only observation of a dedicated, running test stack. No config or log export."""
import argparse
from datetime import datetime, timezone
import http.client
import ipaddress
import json
from pathlib import Path
import re
import socket
import ssl
import subprocess
import time

HOURS_72 = 72 * 3600
DOCKER = ['docker', '--host', 'unix:///var/run/docker.sock']


class ObservationError(ValueError):
    """Safe, fixed text for reports. Never include response data or stderr."""


def sample(projects, run=subprocess.check_output):
    rows = {}
    for project in projects:
        ids = run([*DOCKER,'ps','-aq','--no-trunc','--filter','label=com.docker.compose.project='+project],
                  text=True, timeout=20, stderr=subprocess.DEVNULL).split()
        if not ids:
            raise ObservationError('Missing test project')
        fields = ('{{.Id}} {{.State.Status}} {{.RestartCount}} '
                  '{{with index .State "Health"}}{{.Status}}{{else}}none{{end}} {{.State.StartedAt}}')
        result = run([*DOCKER,'inspect','--type','container','--format',fields,*ids],
                     text=True, timeout=30, stderr=subprocess.DEVNULL)
        observed = {}
        for line in result.splitlines():
            cid, state, restarts, health, started = line.split()
            if state!='running' or health not in ('healthy','none'):
                raise ObservationError('Stopped or unhealthy container')
            # A manual stop/start can leave Docker's restart count unchanged.
            observed[cid] = (int(restarts), started)
        if observed.keys() != set(ids):
            raise ObservationError('Incomplete container inventory')
        rows.update(observed)
    return rows


def get(client, path):
    try:
        client.request('GET',path)
        response = client.getresponse()
        data = response.read(65537)
        if response.status != 200 or len(data)>65536:
            raise ObservationError('Unexpected HTTP response')
        return data
    finally:
        client.close()


def http_probe(root, player):
    settings = json.loads((root/'installation.json').read_text())
    address = ipaddress.IPv4Address(settings['host'])
    host, port = str(address), settings['port']
    if not address.is_private or address.is_unspecified or type(port)!=int or not 1024<=port<=65535:
        raise ObservationError('Invalid manager address')
    context = ssl.create_default_context(cafile=str(root/'web/cert.pem'))

    def check():
        # Recheck local ownership on every poll. No proxy, redirect or login.
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as sock:
            sock.bind((host,0))
        manager = http.client.HTTPSConnection(host,port,timeout=8,context=context)
        if json.loads(get(manager,'/api/health')) != {'ok':True}:
            raise ObservationError('Manager health check failed')
        if player=='jellyfin':
            data = get(http.client.HTTPConnection(host,8096,timeout=8),'/System/Info/Public')
            if json.loads(data).get('StartupWizardCompleted') is not True:
                raise ObservationError('Jellyfin is not ready')
        if player=='plex':
            data = get(http.client.HTTPConnection(host,32400,timeout=8),'/identity')
            if b'<MediaContainer ' not in data or b'machineIdentifier=' not in data:
                raise ObservationError('Plex identity unavailable')
        return ['manager'] + ([player] if player else [])
    return check


def monitor(projects, duration, interval, probe=None):
    start = time.monotonic()
    original = None
    count = 0
    last = start
    wall = time.time()
    while True:
        current = sample(projects)
        if original is not None and original!=current:
            raise ObservationError('Container inventory or restart changed')
        original = current
        checks = probe() if probe else []
        now, stamp = time.monotonic(), time.time()
        # CLOCK_MONOTONIC can exclude time spent suspended on Linux.
        if max(now-last,stamp-wall)>2*interval+60 or stamp<wall:
            raise ObservationError('Observation gap detected')
        last, wall = now, stamp
        count += 1
        elapsed = now-start
        print(json.dumps(dict(time=datetime.now(timezone.utc).isoformat(),containers=len(current),
                              checks=count,seconds=int(elapsed),complete=elapsed>=duration,
                              observed72h=elapsed>=HOURS_72,http=checks)), flush=True)
        if elapsed >= duration:
            return
        time.sleep(min(interval, duration-elapsed))


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stacks', nargs='+')
    parser.add_argument('--seconds', type=int, default=HOURS_72)
    parser.add_argument('--interval', type=int, default=60)
    parser.add_argument('--manager', type=Path, help='Also verify HTTPS using this local installation directory')
    parser.add_argument('--player', choices=('jellyfin','plex'), help='Check default player port and manager HTTPS')
    args = parser.parse_args()
    if not all(re.fullmatch('[a-z0-9][a-z0-9_-]{0,47}', n) for n in args.stacks):
        parser.error('Enter a valid Compose project name.')
    if not 0<args.interval<=300 or args.seconds<1:
        parser.error('Use a positive duration and a polling interval between 1 and 300 seconds.')
    try:
        probe = None
        if args.manager or args.player:
            probe = http_probe(args.manager or Path.home()/'mediabox-web', args.player)
        monitor(sorted({'mediabox-management', *args.stacks}),args.seconds,args.interval,probe)
    except ObservationError as err:
        raise SystemExit(str(err)) from None
    except (ValueError, KeyError, TypeError, AttributeError, OSError, subprocess.SubprocessError,
            http.client.HTTPException):
        raise SystemExit('Check local Docker access, manager address, certificate and selected player.') from None
