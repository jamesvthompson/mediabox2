"""Plan validation, least-privilege network models and secret lifecycle without Docker."""
import base64
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'lib'))
import engine
import network_tools as tools
import settings
import volumes


class NetworkTools(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.apps = settings.catalog()
        self.auth = 'tskey-auth-' + 'a' * 40
        self.key = base64.b64encode(bytes(range(32))).decode()

    def plan(self, names, **options):
        env = settings.defaults(self.root, '192.0.2.4', '192.0.2.0/24')
        ids = settings.resolve(names, self.apps)
        env.update(MEDIABOX_SERVICES=' '.join(ids), **options)
        tools.configure(env, ids, self.root)
        settings.validate(env, self.apps)
        return env

    def test_openvpn_and_wireguard_for_proton(self):
        for provider in tools.PROVIDERS:
            with self.subTest(provider=provider):
                wg = provider == 'proton-wg'
                env = self.plan(['gluetun'], GLUETUN_PROVIDER=provider, GLUETUN_USER='service',
                                GLUETUN_PASS=self.key if wg else 'passphrase')
                self.assertEqual(env['GLUETUN_BACKEND'], 'protonvpn' if wg else provider)
                self.assertEqual(env['GLUETUN_PROTOCOL'], 'wireguard' if wg else 'openvpn')
                self.assertEqual('GLUETUN_USER' in env, not wg)
                self.assertEqual(env['MEDIABOX_SERVICES'], 'gluetun gluetun-qbit')
                self.assertNotIn('gluetun-qbit', settings.public(self.apps))
        self.assertEqual(list(self.root.iterdir()), [])

    def test_refuse_invalid_service_credentials(self):
        for provider, username, password in (
            ('unknown', 'someone', 'example'), ('nordvpn', 'someone', ''),
            ('private internet access', '', 'example'), ('protonvpn', 'someone', 'line\nbreak'),
            ('proton-wg', '', 'short'), ('proton-wg', '', 'X' * 43 + '='),
            ('proton-wg', '', base64.b64encode(bytes(31)).decode()),
        ):
            with self.subTest(provider=provider), self.assertRaises(ValueError):
                self.plan(['gluetun'], GLUETUN_PROVIDER=provider, GLUETUN_USER=username,
                          GLUETUN_PASS=password)

    def test_unknown_missing_disabled_duplicate_and_admin_apps_rejected(self):
        for targets in ('', 'emby', 'dozzle', 'jellyfin,dozzle', 'jellyfin,jellyfin',
                        'http://localhost:8000', 'jellyfin:9000', 'tailscale'):
            with self.subTest(targets=targets), self.assertRaises(ValueError):
                self.plan(['tailscale', 'jellyfin', 'dozzle'], TS_APPS=targets, TS_AUTHKEY=self.auth)
        for key in ('', 'tskey-client-'+'a'*24, 'tskey-auth-short'):
            with self.assertRaises(ValueError):
                self.plan(['tailscale','jellyfin'], TS_APPS='jellyfin', TS_AUTHKEY=key)

    def test_selected_targets_only_and_distinct_private_ports(self):
        env = self.plan(['tailscale','jellyfin','emby','seerr'], TS_APPS='jellyfin, emby',
                        TS_AUTHKEY=self.auth, TS_SERVE_JSON='{"AllowFunnel":{"arbitrary":true}}')
        self.assertEqual(env['TS_APPS'], 'emby,jellyfin')
        config = json.loads(env['TS_SERVE_JSON'])
        self.assertEqual(set(config), {'TCP','Web'})
        self.assertEqual(config['TCP'], {'8096': {'HTTPS':True}, '8696': {'HTTPS':True}})
        self.assertEqual(set(config['Web']), {'${TS_CERT_DOMAIN}:8096','${TS_CERT_DOMAIN}:8696'})
        for name in ('jellyfin','emby'):
            port = tools.TARGETS[name][1]
            self.assertEqual(config['Web'][f'${{TS_CERT_DOMAIN}}:{port}'],
                             {'Handlers': {'/': {'Proxy':f'http://{name}:8096'}}})
        all_apps = json.loads(tools.serve_config(tools.TARGETS))
        self.assertEqual(len(all_apps['TCP']), len(tools.TARGETS))
        for name, (internal, private) in tools.TARGETS.items():
            self.assertIn(name, settings.public(self.apps))
            self.assertIn(f':{internal}', (ROOT/'modules'/(name+'.yml')).read_text())
            self.assertEqual(int(self.apps[name]['port']), private)

    def test_clean_preview_and_apply(self):
        env = self.plan(['tailscale','jellyfin','gluetun'], GLUETUN_PROVIDER='proton-wg',
                        GLUETUN_PASS=self.key, TS_APPS='jellyfin', TS_AUTHKEY=self.auth)
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertFalse(tools.SENSITIVE & settings.KEYS)
        with self.assertRaisesRegex(ValueError, 'Unknown settings key'):
            settings.encode(env)
        with patch.dict(os.environ, {k:'private' for k in tools.SENSITIVE}), patch.object(engine,'run') as run:
            engine.Stack(env, self.apps).call('config')
            self.assertFalse(tools.SENSITIVE.intersection(run.call_args.args[1]))
        for name in ('gluetun','tailscale'):
            (self.root/name).mkdir()
        vpn = self.root/'gluetun/wireguard_private_key'
        auth = self.root/'tailscale/.mb-enroll'
        with tools.enrollment(env, self.root):
            self.assertFalse(tools.SENSITIVE.intersection(env))
            encoded = settings.encode(env)
            for file, value in ((auth,self.auth), (vpn,self.key)):
                self.assertEqual(file.read_text(), value)
                self.assertEqual(file.stat().st_mode & 0o777, 0o600)
                self.assertNotIn(value, encoded)
            settings.atomic(self.root/'tailscale/tailscaled.state', '{"_current-profile":"id","_profiles":"p"}')
        self.assertFalse(auth.exists())
        self.assertTrue(vpn.exists())
        self.assertEqual(tools.required('gluetun',env,self.root), set())
        self.assertNotIn('TS_AUTHKEY', tools.required('tailscale',env,self.root))
        # Existing state is sufficient for updates and restarting after a restore.
        settings.atomic(self.root/'.env', encoded)
        saved = settings.read_env(self.root/'.env')
        with tools.enrollment(saved, self.root):
            self.assertFalse(auth.exists())

    def test_failure_erases_auth_and_restores_old_provider(self):
        for name in ('gluetun','tailscale'):
            (self.root/name).mkdir()
        old = self.plan(['gluetun'], GLUETUN_PROVIDER='nordvpn', GLUETUN_USER='original',
                        GLUETUN_PASS='passphrase')
        with tools.enrollment(old, self.root):
            pass
        with self.assertRaises(ValueError):
            self.plan(['gluetun'], GLUETUN_PROVIDER='protonvpn')
        new = self.plan(['gluetun','tailscale','plex'], GLUETUN_PROVIDER='proton-wg',
                        GLUETUN_PASS=self.key, TS_APPS='plex', TS_AUTHKEY=self.auth)
        with self.assertRaises(RuntimeError), tools.enrollment(new, self.root):
            self.assertFalse((self.root/'gluetun/openvpn_user').exists())
            raise RuntimeError('VPN failed to start')
        self.assertEqual((self.root/'gluetun/openvpn_user').read_text(), 'original')
        self.assertFalse((self.root/'gluetun/wireguard_private_key').exists())
        self.assertFalse((self.root/'tailscale/.mb-enroll').exists())
        self.assertEqual(tools.required('gluetun',old,self.root), set())

    def test_sign_in_after_interrupted_boot(self):
        (self.root/'tailscale').mkdir()
        settings.atomic(self.root/'tailscale/tailscaled.state', '{"_machinekey":"unfinished"}')
        self.assertIn('TS_AUTHKEY', tools.required('tailscale',{},self.root))
        with self.assertRaisesRegex(ValueError, 'one-time'):
            self.plan(['tailscale','jellyfin'], TS_APPS='jellyfin')

    def test_corrupt_state_does_not_block_other_apps(self):
        (self.root/'tailscale').mkdir()
        settings.atomic(self.root/'tailscale/tailscaled.state', 'unreadable')
        tools.required('tailscale', {}, self.root)
        self.plan(['jellyfin'])
        with self.assertRaisesRegex(ValueError, 'Tailscale state'):
            self.plan(['jellyfin','tailscale'], TS_APPS='jellyfin', TS_AUTHKEY=self.auth)

    def test_moved_web_port_matches_firewall_client_and_publication(self):
        env = self.plan(['gluetun'], GLUETUN_PROVIDER='proton-wg', GLUETUN_PASS=self.key,
                        MB_PORTS='{"gluetun":8091}', MB_STORAGE='{}')
        with patch.object(volumes, 'ROOT', self.root):
            overlay = volumes.override(env, env['MEDIABOX_SERVICES'].split())
        self.assertIn('192.0.2.4:8091:8091', overlay)
        self.assertIn('FIREWALL_INPUT_PORTS: "8091"', overlay)
        self.assertIn('WEBUI_PORT: "8091"', overlay)
        self.assertEqual(overlay.count('  gluetun-qbit:'), 1)
        self.assertIn('/data', overlay)

    def test_reject_linked_credentials_and_unprepared_paths(self):
        env = self.plan(['tailscale','jellyfin'], TS_APPS='jellyfin', TS_AUTHKEY=self.auth)
        with self.assertRaisesRegex(ValueError, 'Prepare'), tools.enrollment(env.copy(),self.root):
            self.fail('should not run before path preparation')
        (self.root/'tailscale').mkdir()
        protected = self.root/'file'
        protected.write_text('untouched')
        (self.root/'tailscale/.mb-enroll').symlink_to(protected)
        with self.assertRaises(ValueError), tools.enrollment(env,self.root):
            self.fail('should not follow links')
        self.assertEqual(protected.read_text(), 'untouched')

    def test_unrelated_stack_does_not_get_network_secrets(self):
        env = self.plan(['plex'], **{k:'unused' for k in tools.INPUTS | tools.KEYS})
        self.assertFalse((tools.INPUTS | tools.KEYS).intersection(env))

    def test_templates_are_restricted(self):
        vpn, client, private = ((ROOT/'modules'/f'{name}.yml').read_text() for name in
                                ('gluetun','gluetun-qbit','tailscale'))
        self.assertIn('condition: service_healthy', client)
        self.assertIn('network_mode: service:gluetun', client)
        self.assertNotIn('ports:', client)
        self.assertIn('FIREWALL_INPUT_PORTS=8090', vpn)
        self.assertNotIn('FIREWALL_OUTBOUND_SUBNETS', vpn)
        self.assertIn('TS_USERSPACE=true', private)
        for unsafe in ('network_mode: host', 'docker.sock', 'cap_add:', 'devices:', 'ports:', 'Funnel'):
            self.assertNotIn(unsafe, private)
        for key in tools.SENSITIVE:
            self.assertNotIn('${'+key, vpn+private+client)


if __name__ == '__main__':
    unittest.main()
