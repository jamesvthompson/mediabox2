"""Read-only observation of a dedicated, running test stack. No config or log export."""
import argparse
from datetime import datetime, timezone
import json
import re
import subprocess
import time


def sample(projects, run=subprocess.check_output):
    rows = {}
    for project in projects:
        ids = run(['docker','ps','-aq','--no-trunc','--filter','label=com.docker.compose.project='+project],
                  text=True, timeout=20).split()
        if not ids:
            raise ValueError('Missing test project')
        fields = '{{.Id}} {{.State.Status}} {{.RestartCount}} {{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}'
        result = run(['docker','inspect','--type','container','--format',fields,*ids], text=True, timeout=30)
        for line in result.splitlines():
            cid, state, restarts, health = line.split()
            if state!='running' or health not in ('healthy','none'):
                raise ValueError('Stopped or unhealthy container')
            rows[cid] = int(restarts)
        if set(ids)-rows.keys():
            raise ValueError('Incomplete container inventory')
    return rows


def monitor(projects, duration, interval):
    start = time.monotonic()
    original = None
    count = 0
    last = start
    while True:
        now = time.monotonic()
        if now - last > 2 * interval + 60:
            raise ValueError('Observation gap detected')
        current = sample(projects)
        if original is not None and original!=current:
            raise ValueError('Container inventory or restart count changed')
        original = current
        last = now
        count += 1
        elapsed = time.monotonic()-start
        print(json.dumps(dict(time=datetime.now(timezone.utc).isoformat(),containers=len(current),
                              checks=count,seconds=int(elapsed),complete=elapsed>=duration)), flush=True)
        if elapsed >= duration:
            return
        time.sleep(min(interval, duration-elapsed))


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stacks', nargs='+')
    parser.add_argument('--seconds', type=int, default=72*3600)
    parser.add_argument('--interval', type=int, default=60)
    args = parser.parse_args()
    if not all(re.fullmatch('[a-z0-9][a-z0-9_-]{0,47}', n) for n in args.stacks):
        parser.error('Enter a valid Compose project name.')
    if not 0<args.interval<=300 or args.seconds<1:
        parser.error('Use a positive duration and a polling interval between 1 and 300 seconds.')
    try:
        monitor(sorted({'mediabox-management', *args.stacks}),args.seconds,args.interval)
    except (ValueError, OSError, subprocess.SubprocessError) as err:
        raise SystemExit(str(err) if isinstance(err,ValueError) else 'Docker health check unavailable.') from None
