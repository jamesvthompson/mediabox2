"""Run real snapshot and restore operations, replacing only Docker with a test double."""
import json
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'lib'))
import engine
import project
import recovery
import settings


class RestorePreflight(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.addCleanup(settings.PROJECT.reset, settings.PROJECT.set(self.root))
        self.apps = settings.catalog()
        env = settings.defaults(self.root, '127.0.0.1', '127.0.0.0/8')
        env.update(MEDIABOX_SERVICES='navidrome', MB_STORAGE='{}')
        self.media = Path(env['MUSICDIR'])
        self.media.mkdir(parents=True)
        self.db = self.root/'navidrome/db'
        self.db.parent.mkdir()
        self.db.write_bytes(b'saved')
        lock = dict(services=dict(navidrome=dict(image='navidrome/navidrome@sha256:'+'a'*64)))
        settings.atomic(self.root/'.env', settings.encode(env))
        settings.atomic(self.root/'.mounts.json', json.dumps(settings.mount_ids(env)))
        settings.atomic(self.root/'.images.json', json.dumps(lock))
        self.old = project.current(self.apps)
        self.saved = recovery.backup(self.root, self.old.ids)
        self.db.write_bytes(b'current')
        self.commands = []
        self.running = 'navidrome'
        self.on_pull = lambda: None
        self.model = {'navidrome': {}}
        self.enterContext(patch.object(engine, 'check_project'))
        self.enterContext(patch.object(engine.Stack, 'model', return_value=self.model))
        self.enterContext(patch.object(engine.Stack, 'call', autospec=True, side_effect=self.compose))

    def compose(self, stack, *args, **kwargs):
        self.commands.append(args)
        if args[0] == 'pull':
            self.assertEqual(args, ('pull', '--policy', 'missing'))
            self.assertEqual(stack.lock, self.saved/'data/.images.json')
            self.on_pull()
        if args[0] == 'ps':
            return self.running
        return ''

    def assert_untouched(self):
        self.assertEqual(self.db.read_bytes(), b'current')
        self.assertEqual(list((self.root/'backups').iterdir()), [self.saved])
        self.assertTrue(all(cmd[0] in ('ps', 'pull') for cmd in self.commands))

    def test_unavailable_locked_image_leaves_apps_running(self):
        def missing():
            raise RuntimeError('missing image')
        self.on_pull = missing
        with self.assertRaisesRegex(RuntimeError, 'missing image'):
            project.restore(self.saved, self.apps, self.old)
        self.assert_untouched()

    def test_port_claimed_while_app_was_stopped(self):
        self.running = ''
        with socket.socket() as blocker:
            blocker.bind(('127.0.0.1', 0))
            host, port = blocker.getsockname()
            self.model['navidrome']['ports'] = [dict(host_ip=host, published=port)]
            with self.assertRaisesRegex(ValueError, 'already in use'):
                project.restore(self.saved, self.apps, self.old)
        self.assert_untouched()

    def test_budget_includes_both_copies_and_rechecks_after_pull(self):
        required, _ = recovery.check_space(self.root, self.old.ids)
        with patch.object(recovery.shutil, 'disk_usage') as usage:
            usage.return_value.free = required + 1024
            with self.assertRaisesRegex(ValueError, 'Insufficient free space'):
                project.restore(self.saved, self.apps, self.old)
            self.assertFalse(any(cmd[0] == 'pull' for cmd in self.commands))
            usage.return_value.free = required * 2
            self.on_pull = lambda: setattr(usage.return_value, 'free', required + 1024)
            with self.assertRaisesRegex(ValueError, 'Insufficient free space'):
                project.restore(self.saved, self.apps, self.old)
        self.assertTrue(any(cmd[0] == 'pull' for cmd in self.commands))
        self.assert_untouched()

    def test_library_lost_during_pull(self):
        self.on_pull = self.media.rmdir
        with self.assertRaisesRegex(ValueError, 'Storage changed or missing'):
            project.restore(self.saved, self.apps, self.old)
        self.assert_untouched()

    def test_corruption_during_pull_fails_before_downtime(self):
        backup_db = self.saved/'data/navidrome/db'
        for self.running in ('navidrome', ''):
            with self.subTest(running=bool(self.running)):
                backup_db.write_bytes(b'saved')
                self.on_pull = lambda: backup_db.write_bytes(b'changed')
                with self.assertRaisesRegex(ValueError, 'Copy verification failed'):
                    project.restore(self.saved, self.apps, self.old)
                self.assert_untouched()
                self.assertFalse(list(self.root.glob('.restore-*')))

    def test_running_port_reused_and_current_data_retained(self):
        with socket.socket() as occupied:
            occupied.bind(('127.0.0.1', 0))
            host, port = occupied.getsockname()
            self.model['navidrome']['ports'] = [dict(host_ip=host, published=port)]
            project.restore(self.saved, self.apps, self.old)
        names = [cmd[0] for cmd in self.commands]
        self.assertLess(names.index('pull'), names.index('stop'))
        self.assertLess(names.index('down'), names.index('up'))
        self.assertEqual(self.db.read_bytes(), b'saved')
        safety, = set((self.root/'backups').iterdir()) - {self.saved}
        recovery.snapshot_meta(safety)
        self.assertEqual((safety/'data/navidrome/db').read_bytes(), b'current')
