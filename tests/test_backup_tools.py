"""Exercise real file copies and recovery with a fake Docker runtime."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'lib'))
import backup_tools as tools
import engine
import project
import recovery
import settings
import stacks


class BackupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.source, self.target = base / 'original', base / 'replacement'
        self.source.mkdir()
        self.target.mkdir()
        self.apps = settings.catalog()
        self.original = self.source / 'content/movies'
        self.original.mkdir(parents=True)
        (self.original / 'film.mp4').write_bytes(b'untouched')
        self.library = self.target / 'content/new movies'
        self.library.mkdir(parents=True)
        self.env = settings.defaults(self.source, '10.1.1.20', '10.1.1.0/24')
        self.env.update(COMPOSE_PROJECT_NAME=stacks.DEFAULT, MEDIABOX_SERVICES='jellyfin duplicati',
                        MB_STORAGE='{"enabledPaths":["MOVIEDIR"]}', MB_SHARED='["jellyfin"]',
                        DUPLICATI_KEY='private-fixture', DUPLICATI_PASS='private-fixture')
        self.local = settings.defaults(self.target, '10.2.2.8', '10.2.2.0/24')
        self.local.update(COMPOSE_PROJECT_NAME=stacks.DEFAULT, HOSTNAME='replacement')
        self.ids = self.env['MEDIABOX_SERVICES'].split()
        for name in self.ids:
            (self.source / name).mkdir()
        self.db = self.source / 'jellyfin/db'
        self.db.write_bytes(b'original')
        for p in (patch.object(stacks, 'ROOT', self.source),
                  patch.dict(os.environ, MB_ROOTS='[]'),
                  patch.object(engine, 'check_project'), patch.object(engine, 'check_ports'),
                  patch.object(engine.Stack, 'call', return_value=''),
                  patch.object(engine.Stack, 'model', return_value={k: {} for k in self.ids}),
                  patch.object(engine.Stack, 'up')):
            p.start()
            self.addCleanup(p.stop)
        token = settings.PROJECT.set(self.source)
        self.addCleanup(settings.PROJECT.reset, token)
        lock = {name: {'image': name + '@sha256:' + 'f' * 64} for name in self.ids}
        settings.atomic(self.source / '.images.json', json.dumps(dict(services=lock)))
        settings.atomic(self.source / '.env', settings.encode(self.env))
        settings.atomic(self.source / '.mounts.json', json.dumps(settings.mount_ids(self.env)))
        self.stack = project.current(self.apps)
        self.now = datetime(2026, 1, 3, 2, 45, tzinfo=timezone.utc)
        clock = patch.object(tools, '_now', side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)

    def configure(self, frequency='daily', export=False):
        tools.configure(self.stack, dict(frequency=frequency, time='03:00', export=export))

    def test_schedule_and_validation(self):
        self.assertEqual(tools.status(self.source), tools.DEFAULT)
        for body in (dict(frequency='daily', time='24:30', export=False),
                     dict(frequency='hourly', time='07:15', export=False),
                     dict(frequency='weekly', time='00:00', export='yes')):
            with self.assertRaises(ValueError):
                tools.configure(self.stack, body)
        with self.assertRaisesRegex(ValueError, 'Duplicati'):
            tools.configure(Mock(ids=['jellyfin']), dict(frequency='daily', time='03:00', export=True))
        self.configure('weekly')
        self.assertEqual(tools.status(self.source)['next'], '2026-01-04T03:00:00+00:00')
        self.now += timedelta(days=1, minutes=15)
        self.configure('weekly')
        self.assertEqual(tools.status(self.source)['next'], '2026-01-11T03:00:00+00:00')
        self.configure('off')
        self.assertFalse(tools.status(self.source)['next'])
        path = self.source / tools.POLICY
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        path.write_text('{"private-fixture":"unexpected"}')
        self.assertTrue(tools.status(self.source)['lastError'])
        self.assertNotIn('private-fixture', str(tools.status(self.source)))

    def test_skip_busy_and_catch_up_once(self):
        self.configure()
        submit, busy, gate = Mock(), threading.Event(), threading.Lock()
        tools._queue_due(gate, busy, submit)
        submit.assert_not_called()
        self.now += timedelta(days=10)
        busy.set()
        tools._queue_due(gate, busy, submit)
        submit.assert_not_called()
        busy.clear()
        tools._queue_due(gate, busy, submit)
        submit.assert_called_once_with('scheduled-backup', dict(stack=stacks.DEFAULT, action='scheduled-backup'))
        tools.scheduled(self.apps)
        tools.scheduled(self.apps)
        self.assertEqual(len(list((self.source / 'backups').glob('auto-*'))), 1)
        policy = tools.status(self.source)
        self.assertEqual(policy['lastSuccess'], self.now.isoformat())
        self.assertFalse(policy['lastError'])
        self.assertTrue(policy['next'] > policy['lastSuccess'])

    def test_failure_does_not_retry_or_leak(self):
        self.configure()
        self.now += timedelta(hours=1)
        with patch.object(engine, 'snapshot', side_effect=ValueError('private-fixture')) as backup:
            with self.assertRaises(ValueError):
                tools.scheduled(self.apps)
            tools.scheduled(self.apps)
            backup.assert_called_once()
        policy = tools.status(self.source)
        self.assertTrue(policy['lastError'])
        self.assertNotIn('private-fixture', str(policy))
        self.assertFalse(policy['lastSuccess'])

    def test_verified_export_refresh_and_revoke(self):
        self.configure(export=True)
        shared = self.source / tools.SHARE
        latest = shared / 'latest'
        self.assertFalse(latest.exists())
        tools.take(self.stack)
        local = self.source / 'backups' / tools.status(self.source)['published']
        self.assertEqual(recovery.snapshot_meta(latest), recovery.snapshot_meta(local))
        self.assertFalse((latest / 'data/content').exists())
        self.assertFalse((latest / 'data' / tools.SHARE).exists())
        self.assertFalse((latest / 'data/jellyfin/db').samefile(local / 'data/jellyfin/db'))
        self.db.write_bytes(b'updated')
        self.now += timedelta(hours=1)
        tools.scheduled(self.apps)
        self.assertEqual((latest / 'data/jellyfin/db').read_bytes(), b'updated')
        self.assertEqual((local / 'data/jellyfin/db').read_bytes(), b'original')
        self.assertEqual([p.name for p in shared.iterdir()], ['latest'])
        self.configure('off', False)
        self.assertFalse(latest.exists())
        self.assertFalse(tools.status(self.source)['published'])
        recovery.snapshot_meta(local)

    def test_revoke_when_duplicati_removed(self):
        self.configure(export=True)
        tools.take(self.stack)
        published = tools.status(self.source)['published']
        marker = self.source / tools.SHARE / 'latest/snapshot-id.txt'
        self.assertEqual(marker.read_text().strip(), published)
        tools.revoke_removed(self.stack, dict(MEDIABOX_SERVICES='jellyfin'))
        self.assertFalse(marker.exists())
        self.assertFalse(tools.status(self.source)['export'])
        self.assertTrue((self.source / 'backups' / published).exists())

    def test_reject_links_and_preserve_changed_export(self):
        shared = self.source / tools.SHARE
        shared.symlink_to(self.target, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.configure(export=True)
        shared.unlink()
        self.configure(export=True)
        tools.take(self.stack)
        modified = shared / 'latest/data/jellyfin/db'
        modified.write_bytes(b'foreign')
        with self.assertRaisesRegex(ValueError, 'verification'):
            self.configure('off')
        self.assertEqual(modified.read_bytes(), b'foreign')

    def stage(self):
        snapshot = recovery.backup(self.source, self.ids)
        self.path = self.target / 'backups' / snapshot.name
        shutil.copytree(snapshot, self.path)
        settings.PROJECT.set(self.target)
        stacks.ROOT = self.target
        info = tools.inspect(self.target, snapshot.name)
        self.assertEqual(info['folders'], [str(self.original)])
        self.assertNotIn('private-fixture', json.dumps(info))
        return dict(confirmed=True, snapshot=snapshot.name, digest=info['digest'],
                    folders={str(self.original): str(self.library)})

    def test_new_machine(self):
        body = self.stage()
        tools.recover(body, self.apps, self.local)
        restored = project.current(self.apps)
        engine.verify_mounts(restored)
        self.assertEqual(restored.env['MOVIEDIR'], str(self.library))
        self.assertEqual(restored.env['MB_SHARED'], '[]')
        self.assertEqual(restored.env['IP_ADDRESS'], self.local['IP_ADDRESS'])
        self.assertEqual(restored.env['HOSTNAME'], self.local['HOSTNAME'])
        self.assertEqual(restored.env['DUPLICATI_KEY'], self.env['DUPLICATI_KEY'])
        self.assertEqual((self.target / 'jellyfin/db').read_bytes(), b'original')
        self.assertEqual(restored.lock.read_bytes(), self.stack.lock.read_bytes())
        self.assertEqual((self.original / 'film.mp4').read_bytes(), b'untouched')
        recovery.snapshot_meta(self.path)
        engine.Stack.up.assert_called_once()
        with self.assertRaises(ValueError):
            tools.recover(body, self.apps, self.local)

    def test_recovery_rejects_wrong_inputs(self):
        body = self.stage()
        for change in (dict(confirmed=False), dict(snapshot='../other'), dict(digest='stale'),
                       dict(folders={}), dict(folders={str(self.original): str(self.original)}),
                       dict(folders={str(self.original): str(self.library / 'missing')})):
            with self.subTest(change=change), self.assertRaises(ValueError):
                tools.recover(dict(body, **change), self.apps, self.local)
        (self.path / 'data/jellyfin/db').write_bytes(b'corrupt')
        with self.assertRaisesRegex(ValueError, 'verification'):
            tools.recover(body, self.apps, self.local)
        self.assertFalse((self.target / '.env').exists())
        self.assertFalse((self.target / 'jellyfin').exists())
        engine.Stack.up.assert_not_called()

    def test_protect_retained_data_and_refuse_failed_pull(self):
        body = self.stage()
        retained = self.target / 'jellyfin'
        retained.mkdir()
        with self.assertRaisesRegex(ValueError, 'clean stack'):
            tools.recover(body, self.apps, self.local)
        retained.rmdir()
        engine.Stack.call.side_effect = RuntimeError('missing digest')
        with self.assertRaises(RuntimeError):
            tools.recover(body, self.apps, self.local)
        self.assertFalse((self.target / '.env').exists())
        self.assertFalse(retained.exists())
        recovery.snapshot_meta(self.path)
