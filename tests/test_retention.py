"""Exercise rotation only in throwaway installations. No Docker or user disks."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from lib import recovery as rec


class Retention(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.root = self.home / "server"
        self.parent = self.root / "backups"
        self.history = self.parent / ".history-example.json"
        self.app = self.root / "plex"
        self.app.mkdir(parents=True)
        (self.app / "library.db").write_text("media metadata")
        for name in [".mounts.json", ".images.json"]:
            (self.root / name).write_text("{}")
        self.config("2")

    def config(self, count=None, project="example"):
        content = f'COMPOSE_PROJECT_NAME="{project}"\nMEDIABOX_SERVICES="plex"\n'
        if count is not None:
            content += f'BACKUP_KEEP="{count}"\n'
        (self.root / ".env").write_text(content)

    def save(self, complete=True):
        result = rec.backup(self.root, ["plex"], automatic=True)
        if complete:
            with redirect_stdout(StringIO()):
                rec.maintain(self.root, result)
        return result

    def test_opt_in_and_policy(self):
        self.assertEqual(rec.keep_count({}), 0)
        for count in (0, 1, 3, 100):
            self.assertEqual(rec.keep_count({"BACKUP_KEEP":str(count)}), count)
        for bad in ("", -1, "00", 101, "7.3", "3extra", None):
            with self.assertRaises(ValueError):
                rec.keep_count({"BACKUP_KEEP":bad})
        self.config()
        old = self.save()
        self.config("0")
        unlimited = self.save()
        self.assertFalse(self.history.exists())
        self.config("1")
        expired, newest = self.save(), self.save()
        self.assertFalse(expired.exists())
        self.assertTrue(all(s.is_dir() for s in (old, unlimited, newest)))

    def test_only_successful_automatic_snapshots_rotate(self):
        manual = rec.backup(self.root, ["plex"])
        rollback = self.save(complete=False)
        reset = self.parent / "reset-123"
        reset.mkdir()
        archived = self.root / ".recovery-preserved"
        archived.mkdir()
        legacy = self.parent / "legacy"
        shutil.copytree(manual, legacy)
        first, second, latest = self.save(), self.save(), self.save()
        self.assertFalse(first.exists())
        for path in [manual, rollback, reset, archived, legacy, second, latest]:
            self.assertTrue(path.is_dir())
        self.assertEqual(rec.snapshot_meta(latest)["project"], "example")
        self.assertEqual(self.history.stat().st_mode & 0o777, 0o600)

    def test_policy_uses_active_settings_after_commit(self):
        old = self.save()
        newer = self.save(complete=False)
        self.config("1")
        with redirect_stdout(StringIO()):
            rec.maintain(self.root, newer)
        self.assertFalse(old.exists())
        self.assertTrue(newer.exists())
        self.config("0")
        self.save()
        self.assertTrue(newer.exists())

    def test_dry_run_no_deletions_or_writes(self):
        first, next_one = self.save(), self.save()
        history = self.history.read_bytes()
        out = StringIO()
        with redirect_stdout(out):
            rec.report(self.root, ["plex"])
        self.assertIn(first.name, out.getvalue())
        self.assertNotIn(next_one.name, out.getvalue())
        self.assertTrue(first.exists())
        self.assertEqual(self.history.read_bytes(), history)

    def test_tampering_annotations_and_untracked_copy_preserved(self):
        self.config("1")
        damaged = self.save()
        (damaged / "data/plex/library.db").write_text("unexpected")
        annotated = self.save()
        (annotated / "do-not-remove").touch()
        wrong_manifest = self.save()
        path = wrong_manifest / "manifest.json"
        path.write_text(path.read_text() + " ")
        unknown = self.save()
        unknown.rename(self.parent / "off-site")
        shutil.copytree(self.parent / "off-site", unknown)
        latest = self.save()
        self.assertTrue(all(path.exists() for path in [damaged, annotated, wrong_manifest, unknown, latest]))

    def test_invalid_new_snapshot_and_corrupt_history_stop_cleanup(self):
        self.config("1")
        good = self.save()
        bad = self.save(complete=False)
        (bad / "data/.env").unlink()
        with redirect_stderr(StringIO()) as err:
            rec.maintain(self.root, bad)
        self.assertIn("cleanup stopped", err.getvalue())
        self.assertTrue(good.is_dir())
        data = json.loads(self.history.read_text())
        data["items"][0][0] = "../plex"
        self.history.write_text(json.dumps(data))
        with redirect_stderr(StringIO()) as err:
            new = self.save()
        self.assertIn("cleanup stopped", err.getvalue())
        self.assertTrue(good.exists() and new.exists())
        self.assertTrue((self.app / "library.db").exists())

    def test_link_and_mount_protection(self):
        self.config("1")
        old = self.save()
        old.rename(self.home / "outside")
        old.symlink_to(self.home / "outside")
        mounted = self.save()
        orig = Path.read_text
        def mountinfo(path, *a, **kw):
            if path.name == "mountinfo":
                return f"123 123 0:00 / {mounted}/extra rw\n"
            return orig(path, *a, **kw)
        with patch.object(Path, "read_text", mountinfo), redirect_stderr(StringIO()) as err:
            self.save()
        self.assertIn("cleanup stopped", err.getvalue())
        self.assertTrue(mounted.is_dir())
        self.assertTrue(old.is_symlink())
        self.assertTrue((self.home / "outside/manifest.json").is_file())

    def test_project_isolation(self):
        self.config("1")
        old = self.save()
        self.config("1", "second")
        expired, active = self.save(), self.save()
        self.assertTrue(old.exists() and active.exists())
        self.assertFalse(expired.exists())

    def test_space_estimate_excludes_media_and_rechecks_copy(self):
        with patch.object(rec, "_hash", side_effect=AssertionError):
            required, free = rec.check_space(self.root, ["plex"])
            (self.root / "movies").mkdir()
            (self.root / "movies/sample").write_bytes(b"x" * 10000)
            self.assertEqual(required, rec.check_space(self.root, ["plex"])[0])
        self.assertLessEqual(required, free)
        self.assertGreater(required, rec.RESERVE)
        self.assertFalse(self.parent.exists())
        with patch.object(rec.shutil, "disk_usage") as usage:
            usage.return_value.free = required - 1
            with self.assertRaisesRegex(ValueError, "Insufficient free space"):
                rec.check_space(self.root, ["plex"])
            with self.assertRaisesRegex(ValueError, "Insufficient free space"):
                self.save()
        self.assertFalse(list(self.parent.iterdir()))

    def test_inode_forecast(self):
        with patch.object(os, "statvfs") as usage:
            usage.return_value.f_files = 1000
            usage.return_value.f_favail = 0
            usage.return_value.f_frsize = 4096
            with patch.object(rec.shutil, "disk_usage") as space:
                space.return_value.free = 10**10
                with self.assertRaisesRegex(ValueError, "file entries"):
                    rec.check_space(self.root, ["plex"])
