"""Exercise the manager's path preflight without Docker or host configuration."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import runpy
import sys
import unittest
from unittest.mock import patch


INIT = Path(__file__).resolve().parents[1]/'manager/init.py'
BASE = '/home/media/mediabox-web'
OLD = '/srv/media/mediabox'


class InstallPaths(unittest.TestCase):
    def preflight(self, *options, prior=None, reject=False):
        argv = [str(INIT), '--check-paths', '--base', BASE, '--host', '192.168.1.2',
                '--version', 'a'*16, '--gid', '998', '--machine', 'test', '--port', '8443', *options]
        out, err = io.StringIO(), io.StringIO()
        with patch.object(sys, 'argv', argv), patch('os.umask'), \
                patch.object(Path, 'is_symlink', return_value=False), \
                patch.object(Path, 'is_file', return_value=bool(prior)), \
                patch.object(Path, 'read_text', return_value=json.dumps(prior)), \
                redirect_stdout(out), redirect_stderr(err), self.assertRaises(SystemExit) as exit_:
            runpy.run_path(str(INIT))
        self.assertEqual(exit_.exception.code, 2 if reject else None, err.getvalue())
        return out.getvalue().splitlines()

    def test_no_implicit_storage(self):
        self.assertEqual(self.preflight('--legacy', OLD), [OLD])

    def test_only_explicit_media_roots(self):
        for folder in (OLD+'/content', OLD+'/content/TV Shows', '/media/movies'):
            with self.subTest(folder=folder):
                self.assertEqual(self.preflight('--legacy', OLD, '--storage', folder), [folder, OLD])

    def test_project_and_settings_remain_private(self):
        for folder in (OLD, '/srv/media', OLD+'/plex', OLD+'/content-old', OLD+'/content/../plex',
                       OLD+'/content/.hidden', BASE, BASE+'/content'):
            with self.subTest(folder=folder):
                self.assertEqual(self.preflight('--legacy', OLD, '--storage', folder, reject=True), [])

    def test_compose_paths_require_separate_roots(self):
        approved = '/srv/stacks/files'
        for folder in (OLD, OLD+'/content', '/srv/media', BASE, BASE+'/appdata',
                       '/home/media', '/srv/data', '/srv/data/shared', approved+'/nested',
                       '/srv/stacks', '/srv/stacks/../etc', '/srv/.secret', '/etc/ssh'):
            with self.subTest(path=folder):
                self.preflight('--legacy', OLD, '--storage', '/srv/data', '--project', approved,
                               '--project', folder, reject=True)

    def test_projects_retained_and_detached_individually(self):
        one, two = '/srv/stacks/one', '/srv/stacks/two'
        prior = dict(base=BASE, projects=[one], roots=['/mnt/media'])
        self.assertEqual(self.preflight('--project', one, '--project', two, prior=prior),
                         ['/mnt/media', one, two])
        self.assertEqual(self.preflight('--remove-project', one, '--project', two, prior=prior),
                         ['/mnt/media', two])
        self.preflight('--storage', one+'/data', prior=prior, reject=True)
        self.preflight('--legacy', one, prior=prior, reject=True)

    def test_retained_approvals_and_detach(self):
        prior = dict(base=BASE, legacy=OLD, roots=[OLD+'/content'])
        self.assertEqual(self.preflight('--detach-legacy', prior=prior), prior['roots'])
        self.preflight('--detach-legacy', '--storage', OLD+'/plex', prior=prior, reject=True)
        self.preflight('--legacy', OLD, prior=dict(base=BASE, roots=[OLD+'/plex']), reject=True)
