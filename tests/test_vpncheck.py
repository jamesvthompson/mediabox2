"""VPN diagnosis with fake routes and replies only. Never access a provider."""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lib'))
import vpncheck as vpn


class VPN(unittest.TestCase):
    def setUp(self):
        self.stack = SimpleNamespace(ids=['plex',*vpn.CLIENTS],
                                     env=dict(PUID='1000',PGID='1001',COMPOSE_PROJECT_NAME='demo',
                                              PIAPASS='private-value'))
        self.calls=[]
        self.routes={}
        self.nameservers='nameserver 9.9.9.9\nnameserver 8.8.4.4'
        self.ip6='[]'
        self.host='8.8.8.8'
        self.client='1.0.0.1'
        self.rule='-P OUTPUT DROP\n-A OUTPUT -o tun0 -j ACCEPT'
        self.mode='yes\nopenvpn\npia'
        self.restart=False
        self.epoch=10

    def response(self, args, end, error):
        self.calls.append(args)
        if args[:2]==['docker','ps']:
            return 'f'*64
        if args[:2]==['docker','inspect']:
            if self.restart:
                self.epoch+=1
            return 'true '+str(self.epoch)
        client=args[:2]==['docker','exec']
        if client:
            args=args[args.index('f'*64)+1:]
        if args[0]=='ip' and '-4' in args:
            return json.dumps([{'dev':self.routes.get(args[-1],'tun0')}])
        if args[0]=='ip' and '-6' in args:
            return self.ip6
        if args[0]=='printenv':
            self.assertEqual(args[1:],['VPN_ENABLED','VPN_CLIENT','VPN_PROV'])
            return self.mode
        if args[0]=='iptables':
            self.assertEqual(args[1:],['-S','OUTPUT'])
            return self.rule
        if args[0]=='cat':
            self.assertEqual(args[1:],['/etc/resolv.conf'])
            return self.nameservers
        if 'getent' in args:
            return ('4.2.2.1' if client else '4.2.2.2')+' STREAM api.ipify.org'
        if args[0]=='curl':
            self.assertIn('api.ipify.org:443:4.2.2.2',args)
            self.assertIn('--max-time',args)
            self.assertEqual(args[-1],'https://api.ipify.org/')
            self.assertFalse({'-k','--insecure','--location','-L'} & set(args))
            return (self.client if client else self.host)+'\n200 4.2.2.2'
        self.fail('Unexpected command')

    def check(self, selected=()):
        self.output=StringIO()
        with redirect_stdout(self.output),patch.object(vpn,'_run',side_effect=self.response):
            vpn.check(self.stack, selected)

    def test_all_selected_and_private(self):
        self.check()
        for client in vpn.CLIENTS:
            self.assertIn(client+' passed',self.output.getvalue())
            self.assertTrue(any('label=com.docker.compose.service='+client in c for c in self.calls))
        for secret in ('private-value',self.host,self.client,'4.2.2.2','9.9.9.9'):
            self.assertNotIn(secret,self.output.getvalue())
        self.assertNotIn('private-value',repr(self.calls))
        self.assertEqual(4,sum('curl' in c for c in self.calls))
        self.assertTrue(all('1000:1001' in c for c in self.calls if c[0]=='docker' and 'curl' in c))

    def test_wrong_selection_no_probe(self):
        self.stack.ids=['plex']
        for items in ([],['plex'],['qbittorrentvpn'],['--help']):
            with self.assertRaisesRegex(ValueError,'installed'):
                self.check(items)
        self.assertEqual([],self.calls)

    def test_leak_or_missing_route_blocks_probe(self):
        for destination in ('1.1.1.1','208.67.222.222','8.8.4.4','4.2.2.2'):
            with self.subTest(destination=destination):
                self.routes={destination:'eth0'}
                with self.assertRaisesRegex(ValueError,'paused'):
                    self.check(['delugevpn'])
                self.assertNotIn('curl',repr(self.calls))

    def test_firewall_and_mode(self):
        for mode,rule in [('no\nopenvpn\npia',self.rule),(self.mode,'-P OUTPUT ACCEPT'),
                          (self.mode,'-P OUTPUT DROP\n-A OUTPUT -j ACCEPT')]:
            self.mode,self.rule=mode,rule
            with self.assertRaisesRegex(ValueError,'paused'):
                self.check(['qbittorrentvpn'])
        self.assertNotIn('curl',repr(self.calls))

    def test_dns_and_ipv6_uncertainty(self):
        for config in ('', 'nameserver 127.0.0.11', 'nameserver 127.0.0.1',
                       'nameserver ::1', 'nameserver invalid', 'nameserver'):
            self.nameservers=config
            with self.assertRaisesRegex(ValueError,'paused'):
                self.check(['delugevpn'])
        self.nameservers='nameserver 1.1.1.1'
        for self.ip6 in ('invalid JSON','[{}]','[{"addr_info":[{"scope":"global"}]}]'):
            with self.assertRaisesRegex(ValueError,'paused'):
                self.check(['delugevpn'])
        self.assertNotIn('curl',repr(self.calls))

    def test_same_ip_unsafe_or_malformed_endpoint(self):
        for ip in (self.host,'192.168.10.12','invalid private-value','127.0.0.1','9.9.9.9\n301 4.2.2.2'):
            self.client=ip
            with self.assertRaisesRegex(ValueError,'paused'):
                self.check(['delugevpn'])
            self.assertNotIn('private-value',self.output.getvalue())
            self.assertNotIn(self.host,self.output.getvalue())

    def test_restarted_while_checking(self):
        self.restart=True
        with self.assertRaisesRegex(ValueError,'paused'):
            self.check(['delugevpn'])
        self.assertNotIn(' passed',self.output.getvalue())

    def test_timeout_redaction(self):
        with patch.object(vpn.time,'monotonic',return_value=40), \
             patch.object(vpn.subprocess,'run',side_effect=subprocess.TimeoutExpired('private-value',5)) as call:
            with self.assertRaisesRegex(ValueError,'^retry$'):
                vpn._run(['curl'],43,'retry')
            self.assertEqual(call.call_args.kwargs['timeout'],3)
            with self.assertRaisesRegex(ValueError,'timed out'):
                vpn._run(['curl'],39,'retry')
            call.assert_called_once()

    def test_guest_fixture_requires_disposable_machine_and_offline_client(self):
        with patch.dict(os.environ, {'MB_FRESH_GUEST':'1'}, clear=True), \
                patch.object(vpn.os,'getuid',return_value=1000) as uid, \
                patch.object(vpn.Path,'is_file',return_value=True), \
                patch.object(vpn.Path,'read_text',return_value='ordinary-guest') as marker, \
                patch.object(vpn,'_run',return_value='bridge') as run:
            with self.assertRaisesRegex(ValueError,'Disposable'):
                vpn.assert_isolated_fixture('b'*64)
            marker.return_value='mediabox-web-test\n'
            with self.assertRaisesRegex(ValueError,'Disposable'):
                vpn.assert_isolated_fixture('bad')
            uid.return_value=0
            with self.assertRaisesRegex(ValueError,'Disposable'):
                vpn.assert_isolated_fixture('b'*64)
            run.assert_not_called()
            uid.return_value=1000
            with self.assertRaisesRegex(ValueError,'external'):
                vpn.assert_isolated_fixture('b'*64)
            run.side_effect=['none','[{"dev":"lo"}]',ValueError()]
            with redirect_stdout(StringIO()):
                vpn.assert_isolated_fixture('b'*64)

    def test_control_is_isolated(self):
        with patch.dict(os.environ,RUNNER_ENVIRONMENT='github-hosted',GITHUB_ACTIONS='true'):
            with patch.object(vpn,'_run',return_value='bridge'),self.assertRaisesRegex(ValueError,'external'):
                vpn.assert_isolated_fixture('a'*64)
            with patch.object(vpn,'_run',side_effect=['none','[{"dev":"lo"}]',ValueError()]), \
                    redirect_stdout(StringIO()):
                vpn.assert_isolated_fixture('a'*64)
            with patch.object(vpn,'_run',side_effect=['none','[{"dev":"lo"}]','[{"dev":"tun0"}]']), \
                    self.assertRaisesRegex(AssertionError,'unexpectedly'):
                vpn.assert_isolated_fixture('a'*64)
