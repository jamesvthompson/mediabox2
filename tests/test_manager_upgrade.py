"""Failure injection for manager changes. Never use a host Docker daemon here."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'lib'))
import manager_upgrade as manager
import copy_storage
import settings


OLD, NEW = 'a'*16, 'b'*40
RELEASE = '1.0.0-beta.1'


def pair(version, release):
    return dict(version=version, release=release, worker='sha256:'+version[0]*64, web='sha256:'+'c'*64)


class Changes(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.data = self.base/'appdata'
        self.state = self.base/'worker'
        self.store = self.state/'manager.json'
        self.web = self.base/'web'
        for folder in (self.data, self.state, self.web):
            folder.mkdir()
        (self.base/'.manager-install').touch()
        (self.web/'auth.json').write_text('private')
        (self.web/'key.pem').write_text('original')
        self.roots = ['/mnt/a', '/mnt/b']
        self.settings = self.base/'installation.json'
        self.compose = self.base/'compose.yaml'
        manager.save(self.settings, dict(roots=self.roots))
        config = {n:dict(image='mediabox-'+n+':'+OLD) for n in ('web','worker')}
        config['worker'].update(environment=dict(MB_VERSION=OLD, MB_ROOTS=json.dumps(self.roots)),
                                volumes=[dict(source=p, target=p) for p in self.roots])
        manager.save(self.compose, dict(services=config))
        for ctx in (patch.object(manager, 'ROOT', self.data), patch.object(manager, 'STATE', self.state),
                    patch.dict(os.environ, MB_ROOTS=json.dumps(self.roots), MB_VERSION=OLD, MB_GID='998')):
            ctx.start()
            self.addCleanup(ctx.stop)
        docker = patch.object(manager, 'docker', return_value='')
        self.docker = docker.start()
        self.addCleanup(docker.stop)
        images = patch.object(manager, 'images', side_effect=pair)
        images.start()
        self.addCleanup(images.stop)
        self.real_images = images.temp_original

    def stage(self):
        manager.change(self.base, 'prepare', [NEW, RELEASE])

    def test_previous_and_current_approvals(self):
        self.stage()
        self.assertEqual(manager.describe()['prepared'], NEW)
        self.assertFalse(self.docker.called)
        manager.change(self.base, 'manager-update', [NEW])
        self.assertEqual(manager.describe()['previous'], OLD)
        self.assertEqual(manager.describe()['prepared'], '')
        manager.change(self.base, 'retire-storage', ['/mnt/a'])
        (self.web/'auth.json').write_text('rotated')
        manager.change(self.base, 'manager-rollback', [])
        worker = manager.read(self.compose)['services']['worker']
        self.assertEqual(worker['image'], 'mediabox-worker:'+OLD)
        self.assertEqual(json.loads(worker['environment']['MB_ROOTS']), ['/mnt/b'])
        self.assertEqual(worker['volumes'], [dict(source='/mnt/b',target='/mnt/b')])
        self.assertEqual(manager.read(self.settings)['roots'], ['/mnt/b'])
        self.assertEqual(manager.describe()['previous'], NEW)
        self.assertEqual((self.web/'auth.json').read_text(), 'rotated')
        self.assertFalse((self.base/'.manager-recovery.json').exists())
        self.assertEqual((self.base/'.manager-tool').read_text().strip(), pair(NEW, RELEASE)['worker'])

    def test_failed_health_restores_project_and_rechecks_both_services(self):
        self.stage()
        saved = self.compose.read_bytes()
        self.docker.side_effect = [ValueError('unhealthy'), '']
        with self.assertRaisesRegex(RuntimeError, 'Previous manager restored'):
            manager.change(self.base, 'manager-update', [NEW])
        self.assertEqual(self.compose.read_bytes(), saved)
        self.assertEqual(manager.describe()['prepared'], NEW)
        self.assertEqual(manager.describe()['previous'], '')
        self.assertIn('restored', manager.describe()['status'])
        self.assertEqual(self.docker.call_count, 2)
        for invocation in self.docker.call_args_list:
            self.assertIn('--wait', invocation.args)
            self.assertIn('mediabox-management', invocation.args)

    def test_failed_repair_restores_keys_auth_and_approvals(self):
        def broken_setup(*args):
            (self.web/'auth.json').unlink()
            (self.web/'pairing').write_text('new')
            (self.web/'key.pem').write_text('replacement')
            self.settings.write_text('{}')
            raise ValueError('bad setup')
        with patch.object(manager, 'install', side_effect=broken_setup), self.assertRaisesRegex(RuntimeError, 'restored'):
            manager.change(self.base, 'install', ['--version', NEW, '--release', RELEASE, '--repair-code'])
        self.assertEqual((self.web/'auth.json').read_text(), 'private')
        self.assertEqual((self.web/'key.pem').read_text(), 'original')
        self.assertFalse((self.web/'pairing').exists())
        self.assertEqual(manager.read(self.settings)['roots'], self.roots)

    def test_fresh_failure_removes_only_partial_manager(self):
        self.compose.unlink()
        self.settings.unlink()
        (self.data/'sentinel').write_text('keep')
        def partial(*args):
            self.compose.write_text('{}')
            self.settings.write_text('{}')
        self.docker.side_effect = [ValueError('failed launch'), '']
        with patch.object(manager, 'install', side_effect=partial), self.assertRaisesRegex(RuntimeError, 'installation failed'):
            manager.change(self.base, 'install', ['--version', NEW, '--release', RELEASE])
        self.assertIn('down', self.docker.call_args.args)
        self.assertFalse(self.compose.exists() or self.settings.exists())
        self.assertEqual((self.data/'sentinel').read_text(), 'keep')

    def test_interrupted_recovery_preserves_checkpoint_until_successful(self):
        self.stage()
        self.docker.side_effect = [ValueError(), ValueError(), '']
        with self.assertRaisesRegex(RuntimeError, 'recovery incomplete'):
            manager.change(self.base, 'manager-update', [NEW])
        journal = self.base/'.manager-recovery.json'
        self.assertTrue(journal.exists())
        self.assertEqual(journal.stat().st_mode & 0o777, 0o600)
        with self.assertRaisesRegex(ValueError, 'Recovered an interrupted'):
            manager.change(self.base, 'manager-rollback', [])
        self.assertFalse(journal.exists())
        self.assertEqual(manager.current_pair(manager.read(self.compose))['version'], OLD)

    def test_update_requires_operator_staged_unchanged_images(self):
        with self.assertRaises(ValueError):
            manager.start('manager-update')
        self.stage()
        with self.assertRaises(ValueError):
            manager.change(self.base, 'manager-update', [OLD])
        info = manager.read(self.store)
        info['prepared']['web'] = 'sha256:'+'d'*64
        manager.save(self.store, info)
        with self.assertRaisesRegex(ValueError, 'images have changed'):
            manager.start('manager-update')
        with self.assertRaises(ValueError):
            manager.start('run')
        self.docker.assert_not_called()

    def test_validate_image_revision_and_full_id(self):
        self.docker.return_value = 'sha256:'+'a'*64+' '+OLD
        self.assertEqual(self.real_images(OLD, RELEASE)['worker'], 'sha256:'+'a'*64)
        with self.assertRaises(ValueError):
            self.real_images(NEW, RELEASE)
        with self.assertRaises(ValueError):
            self.real_images('--user=root', RELEASE)

    def test_launch_only_fixed_local_helper(self):
        self.stage()
        with patch('builtins.print'):
            manager.start('manager-update')
        args = self.docker.call_args.args
        self.assertIn('--pull=never', args)
        self.assertEqual(args[args.index('--network')+1], 'none')
        self.assertEqual(args[-5:], (pair(OLD, '')['worker'], manager.HELPER, str(self.base), 'manager-update', NEW))

    def test_exclusive_lock_rejects_concurrent_requests(self):
        with manager.activity('apply'):
            with self.assertRaises(RuntimeError), manager.lock(self.state, manager.fcntl.LOCK_EX | manager.fcntl.LOCK_NB):
                self.fail('acquired exclusive lock')
        self.assertFalse(manager.busy())
        with manager.lock(self.state, manager.fcntl.LOCK_EX):
            self.assertTrue(manager.busy())
            with self.assertRaises(RuntimeError), manager.activity('apply'):
                self.fail('acquired shared lock')

    def test_offline_stacks_extra_libraries_and_pool_members(self):
        folder = self.data/'projects/theatre'
        folder.mkdir(parents=True)
        env = settings.defaults(folder, '192.168.0.2', '192.168.0.0/24')
        env.update(COMPOSE_PROJECT_NAME='theatre', MEDIABOX_SERVICES='jellyfin prowlarr',
                   MB_STORAGE=json.dumps(dict(extra=dict(MOVIEDIR=['/mnt/a/movies']))))
        (folder/'.env').write_text(settings.encode(env))
        manager.save(folder/'.mounts.json', {'/mnt/a/movies':[], '/mnt/b':[]})
        rows = manager.describe()['storage']
        self.assertEqual(rows[0]['stacks'], ['theatre'])
        self.assertEqual(rows[0]['apps'], ['jellyfin'])
        self.assertEqual(rows[1]['stacks'], ['theatre'])
        for path in self.roots:
            with self.assertRaisesRegex(ValueError, 'theatre'):
                manager.retire(path)
        self.docker.assert_not_called()

    def test_retirement_refuses_unreadable_inventory_unknown_paths_and_actual_binds(self):
        (self.data/'.mounts.json').write_text('{')
        with self.assertRaisesRegex(ValueError, 'inventories'):
            manager.retire('/mnt/a')
        (self.data/'.mounts.json').unlink()
        with self.assertRaisesRegex(ValueError, 'approved'):
            manager.retire('/mnt/a/subfolder')
        self.docker.side_effect = ['abcd', '"outside"\t[{"Type":"bind","Source":"/mnt/a/shows"}]']
        with self.assertRaisesRegex(ValueError, 'still uses'):
            manager.change(self.base, 'install', ['--version', NEW, '--release', RELEASE, '--remove-storage', '/mnt/a'])
        self.assertEqual(manager.read(self.settings)['roots'], self.roots)

    def test_failed_retirement_restores_manager_binds(self):
        self.docker.side_effect = ['', ValueError('unhealthy'), '']
        with self.assertRaisesRegex(RuntimeError, 'restored'):
            manager.change(self.base, 'retire-storage', ['/mnt/a'])
        self.assertEqual(manager.read(self.settings)['roots'], self.roots)
        self.assertEqual(len(manager.read(self.compose)['services']['worker']['volumes']), 2)

    def test_copy_is_approved_offline_and_socketless(self):
        for source, target in (('/mnt/a', '/mnt/a/photos'), ('/etc', '/mnt/b'), ('/mnt/a', '/srv/other'),
                               ('/mnt/a', '/mnt/b/../other')):
            with self.assertRaises(ValueError):
                manager.copy_storage(self.roots, source, target, 'worker')
        self.docker.assert_not_called()
        self.docker.side_effect = ['abcd', '"external"	[{"Type":"bind","Source":"/mnt/a/library"}]']
        with self.assertRaisesRegex(ValueError, 'Stop it'):
            manager.copy_storage(self.roots, '/mnt/a/library', '/mnt/b/copy', 'worker')
        self.docker.side_effect = None
        with patch('builtins.print'):
            manager.copy_storage(self.roots, '/mnt/a/library', '/mnt/b/copy', 'worker')
        args = self.docker.call_args.args
        self.assertIn('type=bind,source=/mnt/a/library,target=/mnt/a/library,readonly', args)
        self.assertIn('type=bind,source=/mnt/b/copy,target=/mnt/b/copy', args)
        self.assertNotIn('docker.sock', str(args))
        self.assertIn('--read-only', args)
        self.assertEqual(args[args.index('--network')+1], 'none')

    def test_verified_copy_preserves_original_and_empty_directories(self):
        source = self.base/'old'
        target = self.base/'new'
        (source/'two words/empty').mkdir(parents=True)
        original = source/'two words/file'
        original.write_bytes(b'library'+bytes(range(256))*8192)
        original.chmod(0o640)
        target.mkdir()
        with patch('builtins.print'):
            copy_storage.transfer(source, target)
        result = target/'two words/file'
        self.assertEqual(original.read_bytes(), result.read_bytes())
        self.assertEqual(result.stat().st_mtime_ns, original.stat().st_mtime_ns)
        self.assertEqual(result.stat().st_mode, original.stat().st_mode)
        self.assertTrue((target/'two words/empty').is_dir())
        with self.assertRaisesRegex(ValueError, 'empty'):
            copy_storage.transfer(source, target)

    def test_copy_rejects_symlinks_special_files_and_no_space_before_writing(self):
        source, target = self.base/'old', self.base/'new'
        source.mkdir()
        target.mkdir()
        (source/'link').symlink_to(self.settings)
        with self.assertRaisesRegex(ValueError, 'links'):
            copy_storage.transfer(source, target)
        (source/'link').unlink()
        os.mkfifo(source/'fifo')
        with self.assertRaisesRegex(ValueError, 'special'):
            copy_storage.transfer(source, target)
        (source/'fifo').unlink()
        (source/'video').write_bytes(b'video')
        with patch('shutil.disk_usage') as usage, self.assertRaisesRegex(ValueError, 'free space'):
            usage.return_value.free = 1
            copy_storage.transfer(source, target)
        self.assertEqual(list(target.iterdir()), [])

    def test_verification_detects_corruption_and_keeps_both_copies(self):
        old, new = self.base/'old', self.base/'new'
        old.mkdir()
        new.mkdir()
        (old/'video').write_bytes(b'video')
        digest = copy_storage.verify_file
        def corrupt(path):
            if path.parent == new:
                path.write_bytes(b'wrong')
            return digest(path)
        with patch.object(copy_storage, 'verify_file', side_effect=corrupt), self.assertRaisesRegex(ValueError, 'verification failed'):
            copy_storage.transfer(old, new)
        self.assertEqual((old/'video').read_bytes(), b'video')
        self.assertTrue((new/'video').is_file())

    def test_parent_approval_blocks_retirement_unless_removed_together(self):
        roots = ['/mnt/library', '/mnt/library/shows']
        self.assertIn('still grants access', manager.storage(self.data, roots)[1]['issue'])
        with self.assertRaisesRegex(ValueError, 'still grants access'):
            manager.check_retirement(self.data, roots, roots[1:])
        self.docker.assert_not_called()
        manager.check_retirement(self.data, roots, roots)

    def test_read_only_access_warns_without_blocking(self):
        with patch.dict(os.environ, MB_LEGACY='/mnt/legacy', MB_PROJECTS='["/mnt/other"]'):
            paths = ['/mnt/legacy/content', '/mnt/other/library', '/mnt/other-backup']
            rows = manager.storage(self.data, paths)
            self.assertIn('Read-only', rows[0]['warning'])
            self.assertIn('/mnt/other', rows[1]['warning'])
            self.assertEqual(rows[2]['warning'], '')
            manager.check_retirement(self.data, paths, paths)
        manager.save(self.settings, dict(roots=self.roots, legacy='/mnt/a', projects=[]))
        with patch('builtins.print') as output:
            manager.change(self.base, 'retire-storage', ['/mnt/a'])
        self.assertIn('Read-only', manager.describe()['status'])
        self.assertTrue(output.called)

    def test_recover_only_resumes_an_interrupted_change(self):
        self.stage()
        original = self.compose.read_bytes()
        manager.checkpoint(self.base, False)
        self.compose.write_text('broken')
        with self.assertRaisesRegex(ValueError, 'Finish recovery'):
            manager.change(self.base, 'copy-storage', self.roots)
        manager.change(self.base, 'recover', [])
        self.assertEqual(self.compose.read_bytes(), original)
        with self.assertRaisesRegex(ValueError, 'already finished'):
            manager.change(self.base, 'recover', [])
        self.assertEqual(manager.describe()['prepared'], NEW)
