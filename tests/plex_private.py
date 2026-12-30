"""Claim Plex once on a disposable private VM. Run on its console, never in CI."""
import argparse
import getpass
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import ssl
import sys
import time
import warnings


class Options(argparse.ArgumentParser):
    def error(self, message):
        # Even an accidentally supplied secret must not be repeated in an error.
        self.print_usage(sys.stderr)
        raise SystemExit('Use --live and enter credentials only at the hidden prompts.')


def secret(prompt):
    with warnings.catch_warnings():
        warnings.simplefilter('error', getpass.GetPassWarning)  # Never fall back to echo.
        return getpass.getpass(prompt)


class Manager:
    def __init__(self, root):
        settings = json.loads((root/'installation.json').read_text())
        address = ipaddress.IPv4Address(settings['host'])
        self.host, self.port = str(address), settings['port']
        private = ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')
        if (settings['base'] != str(root.resolve()) or settings['host'] != self.host or
                type(self.port) != int or not 1024 <= self.port <= 65535 or
                not any(address in ipaddress.IPv4Network(net) for net in private)):
            raise SystemExit('Check the local installation and its private LAN address.')
        self.headers = {'Content-Type': 'application/json', 'Origin': f'https://{self.host}:{self.port}'}
        # Trust only this installation. Avoid SSLKEYLOGFILE from create_default_context.
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        self.context.load_verify_locations(cafile=str(root/'web/cert.pem'))

    def request(self, endpoint, body=None):
        # Binding the source checks local address ownership on every direct connection.
        client = http.client.HTTPSConnection(self.host, self.port, context=self.context,
                                             source_address=(self.host, 0), timeout=30)
        try:
            data = None if body is None else json.dumps(body)
            client.request('GET' if body is None else 'POST', '/api/'+endpoint, data, self.headers)
            reply = client.getresponse()
            if reply.status == 400 and endpoint.startswith('plex?'):
                return None  # The managed server may still be starting.
            if reply.status != 200:
                raise SystemExit('Manager request rejected. Check Mediabox before trying again.')
            result = json.loads(reply.read())
            if endpoint == 'login':
                cookie = reply.getheader('Set-Cookie', '').partition(';')[0]
                if (result['role'] != 'admin' or not result['csrf'] or
                        not re.fullmatch('__Host-mediabox=[A-Za-z0-9_-]+', cookie)):
                    raise SystemExit('Administrator login required.')
                self.headers.update({'Cookie': cookie, 'X-CSRF': result['csrf']})
            return result
        finally:
            client.close()


def check_stack(api, stack):
    state = api.request('state?stack='+stack)
    if (state['installed'] is not True or state['project'] != stack or state['host'] != api.host
            or state['issues'] or 'plex' not in state['config']['services']
            or state['config']['channel'] != 'beta'):
        raise SystemExit('Check the selected stack and its Plex Pass channel in Mediabox.')
    return state


def identity(api, stack, revision=None):
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        info = api.request('plex?stack='+stack)
        if info is not None:
            if (not re.fullmatch('[a-f0-9]{64}', info['revision']) or
                    not re.fullmatch(r'[0-9]+(?:\.[0-9]+){2,4}(?:-[A-Za-z0-9]+)?', info['version'])):
                raise SystemExit('Could not verify the Plex identity or version.')
            if revision is None:
                if info['claimed'] is not False:
                    raise SystemExit('Only an unclaimed Plex server can be used.')
            elif info['claimed'] is not True or info['revision'] != revision:
                raise SystemExit('Cannot confirm the same linked server. Check Plex.')
            return info
        time.sleep(3)
    raise SystemExit('Plex did not become ready. Check Mediabox and the running Plex image.')


def wait_job(api, stack, action, job_id):
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        for job in check_stack(api, stack)['jobs']:
            if job['id'] != job_id:
                continue
            if job['stack'] != stack or job['action'] != action:
                raise SystemExit('Unexpected manager job.')
            if job['status'] == 'success':
                return
            if job['status'] not in ('queued', 'running'):
                raise SystemExit('Job failed. Check the account in Plex before trying again.')
        time.sleep(2)
    raise SystemExit('Job timed out. Check Mediabox and Plex before trying again.')


def exercise(api, stack):
    check_stack(api, stack)
    print('Waiting for managed Plex on stack', stack)
    before = identity(api, stack)
    print('Unclaimed Plex Media Server', before['version'], 'on the Plex Pass channel.')
    print('Sign in to the intended owner account at https://www.plex.tv/claim now.')
    code = secret('Paste a fresh one-time claim code to link this server (hidden): ')
    if not re.fullmatch(r'claim-[A-Za-z0-9_-]{12,128}', code):
        raise SystemExit('Invalid claim code. Nothing submitted.')
    revision = before['revision']
    claim = api.request('action', dict(stack=stack, action='plex-claim', claimCode=code, revision=revision))
    del code
    wait_job(api, stack, 'plex-claim', claim['id'])
    after = identity(api, stack, revision)
    print('Confirmed the same linked Plex server, version', after['version'])
    print('A restart interrupts active streams and checks for Plex Pass releases.')
    if input('Type restart to restart Plex only, or press Enter to skip: ') == 'restart':
        restart = api.request('action', dict(stack=stack, action='restart', app='plex'))
        wait_job(api, stack, 'restart', restart['id'])
        print('Linked Plex version after restart', identity(api, stack, revision)['version'])
    print('Verify ownership and Plex Pass benefits in Plex.')


def main(argv=None):
    parser = Options(description=__doc__, allow_abbrev=False)
    parser.add_argument('--live', action='store_true', required=True)
    parser.add_argument('--manager', type=Path, default=Path.home()/'mediabox-web')
    parser.add_argument('--stack', default='my-stack')
    args = parser.parse_args(argv)
    if ('CI' in os.environ or 'GITHUB_ACTIONS' in os.environ or
            not all(s.isatty() for s in (sys.stdin, sys.stdout, sys.stderr))):
        raise SystemExit('Use a private interactive terminal on the disposable VM.')
    if not re.fullmatch('[a-z0-9][a-z0-9_-]{0,47}', args.stack) or args.stack == 'mediabox-management':
        raise SystemExit('Choose a valid catalog stack.')
    try:
        api = Manager(args.manager)
        if api.request('session')['paired'] is not True:
            raise SystemExit('Pair the manager first.')
        print('Local Mediabox manager', api.headers['Origin'])
        api.request('login', dict(role='admin', password=secret('Mediabox admin password (hidden): ')))
        try:
            exercise(api, args.stack)
        finally:
            api.request('logout', {})
    except (EOFError, KeyboardInterrupt, getpass.GetPassWarning):
        raise SystemExit('Stopped. Use a private terminal with hidden input.') from None
    except (ValueError, KeyError, TypeError, OSError, http.client.HTTPException, RecursionError):
        raise SystemExit('Check the local installation, HTTPS certificate and server status.') from None


if __name__ == '__main__':
    main()
