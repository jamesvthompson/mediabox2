"""Exercise catalog setup without opening sockets or using any physical devices."""
import errno
import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'lib'))
import advanced
import settings
import volumes
import worker


class AdvancedSetup(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.apps = settings.catalog()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.env = settings.defaults(self.root, '192.0.2.10', '192.0.2.0/24')
        self.env['MB_STORAGE'] = '{}'

    def select(self, *names):
        ids = settings.resolve(names, self.apps)
        self.env['MEDIABOX_SERVICES'] = ' '.join(ids)
        return ids

    def test_helpers_are_private_and_only_valid_with_owner(self):
        expected = {
            'gluetun': {'gluetun-qbit'},
            'immich': {'immich-db', 'immich-cache', 'immich-machine-learning'},
            'paperless': {'paperless-db', 'paperless-cache'},
            'scrutiny': {'scrutiny-db', 'scrutiny-collector'},
            'tracearr': {'tracearr-db', 'tracearr-cache'},
        }
        visible = settings.public(self.apps)
        for name, helpers in expected.items():
            with self.subTest(app=name):
                ids = self.select(name, name)
                self.assertEqual(set(ids), {name} | helpers)
                self.assertEqual(len(ids), len(set(ids)))
                self.assertEqual(set(settings.children(name, self.apps)), helpers)
                self.assertTrue(helpers.isdisjoint(visible))
                self.assertEqual(worker.config(self.env)['services'], [name])
                with self.assertRaises(ValueError):
                    worker.array(list(helpers), visible)
                for child in helpers:
                    with self.assertRaisesRegex(ValueError, 'owning app'):
                        settings.validate(dict(self.env, MEDIABOX_SERVICES=child), self.apps)
                with self.assertRaisesRegex(ValueError, 'Incomplete dependency'):
                    settings.validate(dict(self.env, MEDIABOX_SERVICES=name), self.apps)

    def test_optional_office_pair_cannot_be_orphaned(self):
        ids = self.select('paperless-office')
        advanced.configure(self.env, ids, self.apps, self.root)
        self.assertEqual(set(settings.validate(self.env,self.apps)), {
            'paperless', 'paperless-cache', 'paperless-db', 'paperless-office', 'gotenberg'})
        self.assertEqual(settings.children('paperless-office', self.apps), ['gotenberg'])
        self.assertEqual(set(worker.config(self.env)['services']), {'paperless-office','paperless'})
        row = worker.application('paperless-office', self.env, {})
        self.assertEqual(row['depends'], ['paperless'])
        self.assertFalse(row['url'] or row['published'])
        self.assertNotIn('gotenberg',settings.public(self.apps))
        self.select('gotenberg')
        with self.assertRaisesRegex(ValueError,'owning app'):
            settings.validate(self.env,self.apps)
        self.assertEqual(set(self.select('paperless')),{'paperless','paperless-cache','paperless-db'})

    def test_generated_keys_survive_retries_without_becoming_user_inputs(self):
        ids = self.select('paperless', 'scrutiny', 'immich', 'tracearr', 'dispatcharr')
        before = dict(self.env)
        advanced.configure(self.env, ids, self.apps, self.root)
        keys = set(self.env) - set(before)
        self.assertEqual(keys, settings.GENERATED)
        self.assertTrue(keys.isdisjoint(worker.SECRETS))
        self.assertEqual(len(keys), len({self.env[k] for k in keys}))
        self.assertEqual(settings.validate(self.env, self.apps), ids)
        for key in keys:
            self.assertRegex(self.env[key], '^[a-f0-9]{64}$')
        self.assertEqual(list(self.root.iterdir()), [])
        advanced.pending_keys(self.root, self.env, self.apps, before)
        pending = self.root / '.pending-paperless.json'
        self.assertEqual(pending.stat().st_mode & 0o777, 0o600)
        self.assertEqual(set(json.loads(pending.read_text())), {'PAPERLESS_DB_PASS', 'PAPERLESS_SECRET'})
        # A helper initialized its DB before a different service failed startup.
        db = self.root / 'paperless-db'
        db.mkdir()
        (db / 'PG_VERSION').write_text('18\n')
        retry = dict(before)
        advanced.configure(retry, ids, self.apps, self.root)
        self.assertEqual(retry, self.env)
        settings.atomic(self.root / '.env', settings.encode(retry))
        advanced.pending_keys(self.root, retry, self.apps, before, done=True)
        self.assertFalse(list(self.root.glob('.pending-*')))
        saved = settings.read_env(self.root / '.env')
        advanced.configure(saved, ids, self.apps, self.root)
        self.assertEqual(saved, self.env)
        with self.assertRaisesRegex(ValueError, 'Restore'):
            advanced.configure(before, ids, self.apps, self.root)

    def test_bad_credentials_and_unsafe_pending_files_fail_closed(self):
        ids = self.select('scrutiny')
        with self.assertRaises(ValueError):
            settings.validate(self.env, self.apps)
        with self.assertRaises(ValueError):
            advanced.configure(dict(self.env, SCRUTINY_DB_PASS='a'*64), ids, self.apps, self.root)
        pending = self.root / '.pending-scrutiny.json'
        values = dict(SCRUTINY_DB_PASS='b'*64, SCRUTINY_DB_TOKEN='c'*64)
        for payload, mode in [(values, 0o644), (dict(values, OTHER='x'), 0o600),
                              (dict(values, SCRUTINY_DB_TOKEN='malformed'), 0o600)]:
            pending.write_text(json.dumps(payload))
            pending.chmod(mode)
            with self.assertRaises(ValueError):
                advanced.configure(dict(self.env), ids, self.apps, self.root)
        pending.unlink()
        pending.symlink_to('nonexistent')
        with self.assertRaises(ValueError):
            advanced.configure(self.env, ids, self.apps, self.root)

    def test_admin_passwords_are_required_and_private(self):
        for name in ('gotify', 'unpackerr', 'filebrowser-quantum', 'syncthing'):
            with self.subTest(app=name):
                ids = self.select(name)
                key = self.apps[name]['config_requires']
                self.assertIn(key, settings.ADMIN_KEYS)
                self.assertEqual(worker.application(name, self.env, {})['requires'], [key])
                for password in ('', 'too-short'):
                    with self.assertRaises(ValueError):
                        advanced.configure({**self.env, key: password}, ids, self.apps, self.root)
                env = {**self.env, key: 'disposable-only'}
                advanced.configure(env, ids, self.apps, self.root)
                self.assertEqual(settings.validate(env, self.apps), ids)
                response = [worker.config(env), worker.application(name, env, {})]
                self.assertNotIn(env[key], json.dumps(response))
                self.assertEqual(response[1]['requires'], [])

    def test_syncthing_admin_length_and_network(self):
        ids = self.select('syncthing')
        self.env['SYNCTHING_PASS'] = 'é'*37
        with self.assertRaisesRegex(ValueError, '72 UTF-8 bytes'):
            advanced.configure(self.env,ids,self.apps,self.root)
        self.env['SYNCTHING_PASS'] = 'é'*36
        advanced.configure(self.env,ids,self.apps,self.root)
        row = worker.application('syncthing', self.env, {})
        self.assertEqual(row['published'], ['lan:8384/tcp','lan:22000/tcp','lan:22000/udp'])
        self.assertFalse(row['flexible'])

    def test_missing_helper_changes_parent_health_without_revealing_keys(self):
        ids = self.select('scrutiny')
        advanced.configure(self.env, ids, self.apps, self.root)
        statuses = {name: ('running', 'healthy') for name in ids}
        for issue in (None, ('stopped', ''), ('running', 'unhealthy')):
            if issue is None:
                statuses.pop('scrutiny-db')
            else:
                statuses['scrutiny-db'] = issue
            row = worker.application('scrutiny', self.env, statuses)
            self.assertEqual(row['health'], 'unhealthy')
            self.assertNotIn(self.env['SCRUTINY_DB_TOKEN'], json.dumps(row))
            self.assertEqual({a['id'] for a in row['companions']}, set(ids[1:]))
        statuses['scrutiny-db'] = ('running', 'healthy')
        self.assertEqual(worker.application('scrutiny', self.env, statuses)['health'], 'healthy')

    def test_application_and_database_credentials_are_redacted_from_jobs(self):
        ids = self.select('scrutiny', 'gotify')
        self.env['GOTIFY_PASS'] = 'disposable-pass'
        advanced.configure(self.env, ids, self.apps, self.root)
        sensitive = []
        with patch.object(worker, 'ROOT', self.root), patch.object(worker.stacks, 'scope'), \
                patch.object(worker.project, 'locked'), patch.object(worker, 'apply'):
            worker.run_catalog('apply', {'env': self.env}, sensitive)
        for key in ('GOTIFY_PASS', 'SCRUTINY_DB_PASS', 'SCRUTINY_DB_TOKEN'):
            value = self.env[key]
            self.assertNotIn(value, worker.public_output('Value ' + value, sensitive))

    def test_device_discovery_ignores_partitions_and_hides_serials(self):
        for name in ('nvme0n1', 'nvme0n1p1', 'loop0', 'sda', 'sda1', 'dm-0'):
            folder = self.root / name / 'device'
            folder.mkdir(parents=True)
            (folder / 'serial').write_text('private-id-' + name)
        devices = advanced.devices(self.root)
        self.assertEqual(set(devices), {'sda', 'nvme0n1'})
        self.assertNotIn('private-id-', json.dumps(devices))
        (self.root / 'sda/device/serial').write_text('replacement')
        self.assertNotEqual(devices['sda'], advanced.devices(self.root)['sda'])

    @patch.object(advanced, 'devices', return_value={'sda': 'first', 'nvme1n1': 'other'})
    def test_disk_permissions_are_opt_in_and_bound_to_identity(self, devices):
        ids = self.select('scrutiny')
        advanced.configure(self.env, ids, self.apps, self.root)
        self.assertEqual(advanced.overlays(self.env, ids), {})
        devices.assert_not_called()
        for invalid in ('sda1', 'sda,sda', 'sda,', '/dev/sda', '../sda', 'sdz'):
            with self.assertRaises(ValueError):
                advanced.configure(dict(self.env, MB_DISKS=invalid), ids, self.apps, self.root)
        self.env['MB_DISKS'] = 'sda'
        advanced.configure(self.env, ids, self.apps, self.root)
        self.assertEqual(json.loads(self.env['MB_DEVICE_IDS']), {'sda': 'first'})
        advanced.check_devices(self.env)
        rows = advanced.overlays(self.env, ids)
        self.assertEqual(list(rows), ['scrutiny-collector'])
        collector = rows['scrutiny-collector']
        for expected in ('SYS_RAWIO', 'read_only: true', 'create_host_path: false', '/dev/sda:/dev/sda:r'):
            self.assertIn(expected, collector)
        self.assertNotIn('SYS_ADMIN', collector)
        self.assertNotIn('privileged', collector)
        self.assertNotIn('/dev/nvme', collector)
        self.env['MB_DISKS'] += ',nvme1n1'
        advanced.configure(self.env, ids, self.apps, self.root)
        self.assertIn('SYS_ADMIN', volumes.override(self.env, ids))
        with self.assertRaises(ValueError):
            advanced.overlays(self.env, ['gotify'])
        for replacement in ({}, {'sda': 'changed', 'nvme1n1': 'other'}):
            devices.return_value = replacement
            with self.assertRaises(ValueError):
                advanced.check_devices(self.env)
            with self.assertRaises(ValueError):
                advanced.configure(self.env, ids, self.apps, self.root)
        advanced.configure(self.env, self.select('sonarr'), self.apps, self.root)
        self.assertNotIn('MB_DISKS', self.env)
        self.assertNotIn('MB_DEVICE_IDS', self.env)

    @patch.object(advanced.socket, 'socket')
    def test_busy_port_keeps_bind_scope_and_launcher_url(self, factory):
        ids = self.select('filebrowser-quantum', 'gotify')
        bind = factory.return_value.__enter__.return_value.bind
        bind.side_effect = [OSError(errno.EADDRINUSE, 'busy'), None,
                            OSError(errno.EADDRINUSE, 'busy'), None]
        warnings = []
        advanced.allocate(self.env, ids, [], warnings)
        self.assertEqual(len(warnings), 2)
        self.assertEqual(bind.call_args_list, [call(('127.0.0.1', 8011)), call(('127.0.0.1', 8012)),
                                              call(('192.0.2.10', 8088)), call(('192.0.2.10', 8089))])
        rows = advanced.overlays(self.env, ids)
        self.assertIn('127.0.0.1:8012:80', rows['filebrowser-quantum'])
        self.assertIn('192.0.2.10:8089:8080', rows['gotify'])
        row = worker.application('filebrowser-quantum', self.env, {})
        self.assertEqual(row['url'], 'http://127.0.0.1:8012/')
        self.assertEqual(row['published'], ['local:8012/tcp'])
        factory.reset_mock()
        advanced.allocate(self.env, ids, ids, [])
        factory.assert_not_called()
        self.assertEqual(advanced.overlays(self.env, ids), rows)
        advanced.allocate(self.env, [], ids, [])
        self.assertNotIn('MB_PORTS', self.env)

    @patch.object(advanced.socket,'socket')
    def test_second_stack_backup_stays_local_on_its_own_port(self, factory):
        ids = self.select('duplicati')
        factory.return_value.__enter__.return_value.bind.side_effect = [OSError(errno.EADDRINUSE,'busy'),None]
        advanced.allocate(self.env, ids, [], [])
        self.assertIn('127.0.0.1:8201:8200',advanced.overlays(self.env,ids)['duplicati'])
        row = worker.application('duplicati',self.env,{})
        self.assertEqual(row['url'],'http://127.0.0.1:8201/')
        self.assertEqual(row['published'],['local:8201/tcp'])
        self.assertFalse(row['shareable'])

    def test_invalid_overrides_and_bind_errors(self):
        for name, port in [('plex', 8001), ('gotify', 80), ('gotify', 65536),
                           ('gotify', '9001'), ('unpackerr', 8080)]:
            with self.assertRaises(ValueError):
                advanced.overlays(dict(self.env, MB_PORTS=json.dumps({name: port})), ['gotify', 'plex'])
        with patch.object(advanced.socket, 'socket') as factory:
            bind = factory.return_value.__enter__.return_value.bind
            bind.side_effect = PermissionError(errno.EACCES, 'denied')
            with self.assertRaises(PermissionError):
                advanced.allocate(self.env, ['gotify'], [], [])
            bind.side_effect = OSError(errno.EADDRINUSE, 'busy')
            with self.assertRaises(ValueError):
                advanced.allocate(self.env, ['gotify'], [], [])

    @patch.object(advanced.socket, 'socket')
    def test_existing_custom_port_is_reserved_before_new_apps(self, factory):
        ids = self.select('gotify', 'paperless')
        self.env['MB_PORTS'] = json.dumps({'paperless': 8088})
        advanced.allocate(self.env, ids, ['paperless'], [])
        factory.return_value.__enter__.return_value.bind.assert_called_once_with(('192.0.2.10', 8089))
        self.assertEqual(json.loads(self.env['MB_PORTS']), {'paperless': 8088, 'gotify': 8089})

    def test_limits_include_helpers_once(self):
        ids = self.select('immich', 'paperless')
        warnings = []
        with patch.object(advanced.shutil, 'disk_usage', return_value=Mock(free=1024)):
            result = advanced.resources(ids, self.apps, self.root, warnings)
        ram, disk = map(sum, zip(advanced.BUDGET['immich'], advanced.BUDGET['paperless']))
        self.assertEqual((result['memory'], result['storage']), (ram, disk))
        self.assertTrue(any('disk' in s.lower() for s in warnings))

    def test_compatibility_refuses_orphaned_or_published_helpers(self):
        for model in ({'scrutiny-db': {}}, {'scrutiny': {}, 'scrutiny-db': {'ports': ['8086']}}):
            with self.assertRaises(ValueError):
                advanced.compatibility(model, self.apps, self.root)

    def test_postgres_data_must_match_pinned_major(self):
        for name in ('immich', 'paperless', 'tracearr'):
            with self.subTest(app=name):
                db = name + '-db'
                spec = (settings.SOURCE / 'modules' / (db + '.yml')).read_text()
                image = re.search(r'^    image: (\S+)', spec, re.M)[1]
                major = re.search(r':(?:pg)?(\d+)', image)[1]
                parent = self.root / db
                if name != 'tracearr':
                    parent = parent / major / 'docker'
                parent.mkdir(parents=True)
                marker = parent / 'PG_VERSION'
                model = {name: {}, db: {'image': image}}
                marker.write_text(major + '\n')
                advanced.compatibility(model, self.apps, self.root)
                marker.write_text('11\n')
                with self.assertRaisesRegex(ValueError, 'migration'):
                    advanced.compatibility(model, self.apps, self.root)
                self.assertEqual(marker.read_text(), '11\n')
                marker.unlink()
                target = self.root / (db + '.version')
                target.write_text(major)
                marker.symlink_to(target)
                with self.assertRaises(ValueError):
                    advanced.compatibility(model, self.apps, self.root)


if __name__ == '__main__':
    unittest.main()
