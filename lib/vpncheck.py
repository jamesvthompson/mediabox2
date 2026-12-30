"""Opt-in, read-only checks in the installed Binhex clients' network namespaces."""
import ipaddress
import json
import os
from pathlib import Path
import re
import subprocess
import time

from settings import ROOT, project_root, require

CLIENTS = ('qbittorrentvpn', 'delugevpn')
ECHO = 'api.ipify.org'
NOTICE = ('Compare the host and VPN public addresses over HTTPS with api.ipify.org? '
          'The service sees both source addresses. Pause transfers first.')


def _run(args, deadline, message):
    """Bound Docker and network operations. Never log addresses, raw errors or replies."""
    remaining = deadline - time.monotonic()
    require(remaining > 0, 'VPN check timed out. Keep transfers paused and retry.')
    try:
        result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                                timeout=min(12, remaining), check=False)
        if result.returncode == 0 and len(result.stdout) <= 65536:
            return result.stdout.decode('ascii').strip()
    except (OSError, subprocess.SubprocessError, UnicodeError):
        pass
    raise ValueError(message)


def _public(value, message):
    try:
        addr = ipaddress.IPv4Address(value)
    except ValueError:
        raise ValueError(message) from None
    require(addr.is_global and not addr.is_multicast and not addr.is_reserved, message)
    return str(addr)


def _json(text, message):
    try:
        rows = json.loads(text)
    except (ValueError, RecursionError):
        raise ValueError(message) from None
    require(isinstance(rows, list) and all(isinstance(row, dict) for row in rows), message)
    return rows


def _route(run, destination, expected=None):
    error = 'IPv4 tunnel route missing. Wait for OpenVPN and check the selected profile.'
    routes = _json(run(['ip','-j','-4','route','get',destination], error), error)
    require(len(routes) == 1, error)
    device = routes[0].get('dev')
    require(isinstance(device, str) and re.fullmatch(r'(?:tun|tap)[0-9]+', device), error)
    require(expected in (None,device), 'Inconsistent tunnel routes. Keep transfers paused.')
    return device


def _guard(run, admin):
    # These route lookups sample both halves of the IPv4 space without sending packets.
    device = _route(run, '1.1.1.1')
    _route(run, '208.67.222.222', device)
    error = 'Unable to verify IPv6 isolation.'
    interfaces = _json(run(['ip','-j','-6','address','show','scope','global'], error), error)
    for interface in interfaces:
        require(isinstance(interface.get('addr_info'), list), error)
        require(not interface['addr_info'],
                'Global IPv6 address detected. This IPv4 VPN check cannot establish isolation.')
    policy = admin(['iptables','-S','OUTPUT'], 'Cannot read the VPN output firewall policy.')
    rules = policy.splitlines()
    require('-P OUTPUT DROP' in rules and '-A OUTPUT -j ACCEPT' not in rules,
            'The expected default-drop output firewall policy is missing.')
    config = run(['cat','/etc/resolv.conf'], 'Cannot read the client DNS resolver list.')
    servers = []
    for line in config.splitlines():
        fields = line.split()
        if fields[:1] == ['nameserver']:
            require(len(fields) >= 2, 'Check DNS settings in the VPN client.')
            servers.append(fields[1])
    require(0 < len(servers) <= 8, 'Check DNS settings in the VPN client.')
    for server in set(servers):
        try:
            address = ipaddress.IPv4Address(server)
        except ValueError:
            raise ValueError('Only direct IPv4 DNS routes can be verified.') from None
        require(not (address.is_loopback or address.is_multicast or address.is_unspecified),
                'Cannot verify forwarded or local DNS. Review the VPN resolver settings.')
        _route(run, str(address), device)
    return device


def _echo(run, remote):
    error = 'Public address check failed. Check curl, DNS and HTTPS access, then retry.'
    reply = run(['curl','--disable','--silent','--fail','--ipv4','--noproxy','*',
                 '--proto','=https','--connect-timeout','4','--max-time','8','--max-filesize','128',
                 '--resolve',f'{ECHO}:443:{remote}','--write-out','\n%{http_code} %{remote_ip}',
                 f'https://{ECHO}/'], error)
    lines = reply.splitlines()
    require(len(lines) == 2 and lines[-1] == '200 '+remote, error)
    return _public(lines[0], error)


def _probe(host, run, admin):
    """Run only after the operator consents to a comparison via ipify."""
    error = 'Verify VPN settings and restart the selected client.'
    mode = run(['printenv','VPN_ENABLED','VPN_CLIENT','VPN_PROV'], error)
    require(mode.splitlines() == ['yes','openvpn','pia'], error)
    device = _guard(run, admin)
    # Resolve in both places. Do not let a container choose where the host connects.
    for context, lookup in (('VPN client',run), ('Host',host)):
        error = context+' DNS lookup failed. Check nameservers and connectivity.'
        reply = lookup(['timeout','8','getent','ahostsv4',ECHO+'.'], error)
        require(reply.strip(), error)
        remote = _public(reply.split()[0], error)
    _route(run, remote, device)
    baseline = _echo(host, remote)
    actual = _echo(run, remote)
    require(baseline != actual, 'Host and VPN public addresses match. Verify VPN routing before use.')
    require(_guard(run, admin) == device, 'Tunnel changed during the check. Retry.')
    _route(run, remote, device)


def check(stack, selected=()):
    """Examine installed VPN clients only. The caller must obtain user consent first."""
    names = list(dict.fromkeys(selected or [name for name in CLIENTS if name in stack.ids]))
    require(names and set(names) <= set(CLIENTS).intersection(stack.ids),
            'Choose an installed qbittorrentvpn or delugevpn client.')
    failed = []
    for name in names:
        deadline = time.monotonic() + 55

        def host(args, message):
            return _run(args, deadline, message)

        try:
            missing = 'Start the selected client and wait for a stable connection.'
            cid = host(['docker','ps','--no-trunc','--format','{{.ID}}',
                        '--filter','label=com.docker.compose.project='+stack.env['COMPOSE_PROJECT_NAME'],
                        '--filter','label=com.docker.compose.service='+name,
                        '--filter','label=com.docker.compose.project.working_dir='+str(project_root(ROOT))], missing)
            require(re.fullmatch('[a-f0-9]{64}',cid), missing)
            stamp = ['docker','inspect','--format','{{.State.Running}} {{.State.StartedAt}}',cid]
            start = host(stamp, missing)
            require(start.startswith('true '), missing)
            user = stack.env['PUID']+':'+stack.env['PGID']

            def client(args, message):
                return host(['docker','exec','--user',user,cid,*args], message)

            def admin(args, message):
                return host(['docker','exec',cid,*args], message)

            _probe(host, client, admin)
            require(host(stamp, missing) == start, missing)
            print(f'{name} passed. External IPv4 differs from the host. The sampled routes and DNS '
                  'servers use the VPN, no global IPv6 was found and the default output policy drops traffic.')
        except ValueError as exc:
            print(f'{name} needs review. {exc}')
            failed.append(name)
    require(not failed, 'Keep transfers paused. Resolve the VPN checks above and retry.')
    print('This snapshot does not verify upstream DNS privacy or the kill switch after a disconnect.')


def assert_isolated_fixture(cid):
    """Negative control for the disposable, offline app checks. No tunnel or external traffic."""
    hosted = os.getenv('RUNNER_ENVIRONMENT') == 'github-hosted' and os.getenv('GITHUB_ACTIONS') == 'true'
    marker = Path('/var/lib/cloud/data/instance-id')
    guest = (os.getenv('MB_FRESH_GUEST') == '1' and os.getuid() != 0 and marker.is_file()
             and marker.read_text().strip() == 'mediabox-web-test')
    require((hosted or guest) and re.fullmatch('[a-f0-9]{64}',cid), 'Disposable runner required.')
    end = time.monotonic()+10
    mode = _run(['docker','inspect','--format','{{.HostConfig.NetworkMode}}',cid], end, 'Inspect failed.')
    require(mode == 'none', 'Offline fixture must not have external networking.')
    # Check the same iproute2 command against the only interface in this fixture.
    local = _run(['docker','exec',cid,'ip','-j','-4','route','get','127.0.0.1'], end, 'Missing iproute2.')
    routes = _json(local, 'Invalid iproute2 response.')
    require(len(routes) == 1 and routes[0].get('dev') == 'lo', 'Missing loopback interface.')
    try:
        _route(lambda args, error: _run(['docker','exec',cid,*args],end,error), '1.1.1.1')
    except ValueError:
        print('Confirmed that the VPN route check rejects a disconnected client.')
        return
    raise AssertionError('A disconnected client unexpectedly passed the VPN route check.')
