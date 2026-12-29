"""Recovery regressions. All operations run inside a temporary directory."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lib import recovery as rec


class Recovery(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.root = self.home / "server"
        self.root.mkdir()
        (self.root / ".env").write_text('COMPOSE_PROJECT_NAME="example"\nMEDIABOX_SERVICES="plex"\n')
        (self.root / ".mounts.json").write_text("{}")
        (self.root / ".images.json").write_text('{"plex": "saved-image"}')
        (self.root / "plex").mkdir()
        self.db = self.root / "plex" / "library.db"
        self.db.write_text("saved")
        self.old = self.home / "old"
        self.old.mkdir()
        self.env = self.old / ".env"
        self.env.write_text("DLDIR=content\nTVDIR=content/tv\nMOVIEDIR=content/movies\n")
        (self.old / ".mediabox_state").write_text("INSTALLED_SERVICES=plex\n")
        self.compose = self.old / "docker-compose.yml"
        self.compose.write_text("services:\n  plex:\n    image: test\n  arch-delugevpn:\n    image: test\n")
        (self.old / "plex").mkdir()
        (self.old / "plex" / "library.db").write_text("old")
        (self.old / "content").mkdir()
        (self.old / "content" / "movie").write_text("keep")
        self.bin = self.home / "bin"
        self.bin.mkdir()
        fake = self.bin / "docker"
        fake.write_text('#!/bin/sh\n[ "$1" = ps ] || exit 98\nprintf "%s" "$FAKE_PS"\nexit "$FAKE_RC"\n')
        fake.chmod(0o700)
        p = patch.dict(os.environ, {"PATH":str(self.bin) + os.pathsep + os.environ["PATH"],
                                    "FAKE_PS":"", "FAKE_RC":"0"})
        p.start()
        self.addCleanup(p.stop)

    def test_roundtrip(self):
        (self.root / "content").mkdir()
        (self.root / "content" / "movie").write_text("media")
        (self.root / "plex" / "empty").mkdir()
        snapshot = rec.backup(self.root, ["plex"])
        self.assertEqual(rec.snapshot_meta(snapshot), dict(services=["plex"], project="example"))
        self.assertEqual(snapshot.stat().st_mode & 0o777, 0o700)
        self.assertFalse((snapshot / "data" / "content").exists())
        self.db.write_text("newer")
        (self.root / ".images.json").unlink()
        self.assertEqual(rec.restore(self.root, snapshot), ["plex"])
        self.assertEqual((self.root / ".env").stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.db.read_text(), "saved")
        self.assertTrue((self.root / "plex" / "empty").is_dir())
        self.assertEqual(json.loads((self.root / ".images.json").read_text())["plex"], "saved-image")
        self.assertEqual(next(self.root.glob(".recovery-*/plex/library.db")).read_text(), "newer")

    def test_bad_digest_fails_before_replace(self):
        snap = rec.backup(self.root, ["plex"])
        (snap / "data" / "plex" / self.db.name).write_text("damaged")
        self.db.write_text("safe")
        with self.assertRaises(ValueError):
            rec.snapshot_meta(snap)
        with self.assertRaises(ValueError):
            rec.restore(self.root, snap)
        self.assertEqual(self.db.read_text(), "safe")

    def test_invalid_selection_and_unexpected_file(self):
        with self.assertRaises(ValueError):
            rec.backup(self.root, ["../old"])
        snap = rec.backup(self.root, ["plex"])
        (snap / "data" / "mediabox.sh").write_text("")
        with self.assertRaises(ValueError):
            rec.restore(self.root, snap)

    def test_reject_external_link_and_overlap(self):
        pointer = self.root / "plex" / "pointer"
        pointer.symlink_to(self.home)
        with self.assertRaises(ValueError):
            rec.backup(self.root, ["plex"])
        pointer.unlink()
        with (self.root / ".env").open("a") as env:
            env.write(f'TVDIR="{self.root / "plex" / "video"}"\n')
        with self.assertRaises(ValueError):
            rec.backup(self.root, ["plex"])

    def test_destination_space(self):
        with patch.object(rec.shutil, "disk_usage") as usage:
            usage.return_value.free = 0
            with self.assertRaisesRegex(ValueError, "Insufficient"):
                rec.backup(self.root, ["plex"])
        self.assertFalse(list((self.root / "backups").iterdir()))

    def test_partial_swap_rolls_back(self):
        snapshot = rec.backup(self.root, ["plex"])
        self.db.write_text("newer")
        rename = Path.rename
        def fail(path, dest):
            if path.name == "plex" and path.parent.name.startswith(".restore-"):
                raise OSError("injected rename failure")
            return rename(path, dest)
        with patch.object(Path, "rename", fail):
            with self.assertRaisesRegex(OSError, "injected"):
                rec.restore(self.root, snapshot)
        self.assertTrue((self.root / ".env").is_file())
        self.assertEqual(self.db.read_text(), "newer")

    def test_inspect_and_copy_only(self):
        (self.old / ".mediabox_state").write_text("exit 3\n")
        info = rec.inspect_legacy(self.old)
        self.assertEqual(info["services"], ["plex", "delugevpn"])
        self.assertFalse(info["running"])
        self.assertEqual(info["project"], "old")
        dest = self.home / "fresh"
        dest.mkdir()
        self.assertEqual(rec.import_legacy(dest, self.old, ["plex"]), ["plex"])
        self.assertEqual((dest / "plex" / self.db.name).read_text(), "old")
        self.assertFalse((dest / "content").exists())
        self.assertTrue((self.old / "content" / "movie").is_file())
        self.assertTrue((self.old / "plex" / self.db.name).is_file())
        self.assertFalse((dest / ".env").exists())

    def test_inspect_fails_for_generic_folder(self):
        (self.old / ".mediabox_state").unlink()
        with self.assertRaises(ValueError):
            rec.inspect_legacy(self.old)

    def test_reject_running_by_name_or_directory(self):
        for line in ("old\t/other", f"alternate\t{self.old}"):
            os.environ["FAKE_PS"] = line
            with self.assertRaisesRegex(ValueError, "stop the old"):
                rec.import_legacy(self.root, self.old, ["plex"])

    def test_reject_existing_destination(self):
        with self.assertRaisesRegex(ValueError, "existing"):
            rec.import_legacy(self.root, self.old, ["plex"])
        self.assertEqual(self.db.read_text(), "saved")

    def test_legacy_preflight_failure_has_no_side_effects(self):
        os.environ["FAKE_RC"] = "42"
        with self.assertRaises(ValueError):
            rec.import_legacy(self.root, self.old, ["plex"])
        self.assertTrue((self.old / "content" / "movie").exists())
        self.assertEqual(self.db.read_text(), "saved")

    def test_snapshot_directory_inventory_independent_of_templates(self):
        snap = rec.backup(self.root, ["plex"])
        metadata = json.loads((snap / "manifest.json").read_text())
        self.assertEqual(metadata["directories"], ["plex"])
        self.db.write_text("changed")
        with patch.object(rec, "SOURCE", self.home / "no-catalog"):
            self.assertEqual(rec.snapshot_meta(snap)["services"], ["plex"])
            rec.restore(self.root, snap)
        self.assertEqual(self.db.read_text(), "saved")
        metadata["directories"] = ["content"]
        (snap / "manifest.json").write_text(json.dumps(metadata))
        with self.assertRaisesRegex(ValueError, "directory inventory"):
            rec.restore(self.root, snap)

    def test_stateless_app_does_not_claim_stray_directory(self):
        (self.root / ".env").write_text('COMPOSE_PROJECT_NAME="example"\nMEDIABOX_SERVICES="dozzle"\n')
        (self.root / "dozzle").mkdir()
        (self.root / "dozzle/file").write_text("unrelated")
        snap = rec.backup(self.root, ["dozzle"])
        self.assertFalse((snap / "data/dozzle").exists())
        rec.restore(self.root, snap)
        self.assertEqual((self.root / "dozzle/file").read_text(), "unrelated")

    def test_snapshot_rejects_reserved_directories(self):
        for name in ("content", "backups", "projects", ".env", "../app"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                rec._catalog([name], restoring=True)

    def test_legacy_dashboards_and_credentials_stay_on_the_original_server(self):
        self.compose.write_text("services:\n  homer:\n    image: test\n  dashy:\n    image: test\n  dozzle:\n    image: test\n")
        app = self.old / "homer"
        app.mkdir()
        (app / "env.txt").write_text("private")
        (self.old / "dashy").symlink_to(app, target_is_directory=True)
        self.assertEqual(rec.import_legacy(self.root, self.old), [])
        self.assertFalse((self.root / "homer").exists())
        self.assertFalse((self.root / "dashy").exists())
        self.assertEqual((app / "env.txt").read_text(), "private")
        self.assertTrue((self.old / "dashy").is_symlink())

    def test_bad_owner_and_group_rejected(self):
        for prop, identity in [("getuid", os.getuid()), ("getgid", os.getgid())]:
            with patch.object(rec.os, prop, return_value=identity + 1):
                with self.assertRaisesRegex(ValueError, "preserve owner"):
                    rec.backup(self.root, ["plex"])
        self.assertFalse(list((self.root / "backups").iterdir()))

    def test_missing_image_lock_or_manifest(self):
        snap = rec.backup(self.root, ["plex"])
        (snap / "manifest.json").unlink()
        with self.assertRaisesRegex(ValueError, "manifest"):
            rec.restore(self.root, snap)
        (self.root / ".images.json").unlink()
        with self.assertRaisesRegex(ValueError, "image lock"):
            rec.backup(self.root, ["plex"])

    def test_json_paths_and_nested_mount(self):
        media = self.home / 'disk "one" / TV shows'
        with (self.root / ".env").open("a") as env:
            env.write("TVDIR=" + json.dumps(str(media)) + "\n")
        snap = rec.backup(self.root, ["plex"])
        self.assertEqual(rec.snapshot_meta(snap)["project"], "example")
        orig = Path.read_text
        def fake(path, *a, **kw):
            if path.name == "mountinfo":
                return f"123 123 0:00 / {self.root}/plex/nested rw\n"
            return orig(path, *a, **kw)
        with patch.object(Path, "read_text", fake):
            with self.assertRaisesRegex(ValueError, "nested mount"):
                rec.restore(self.root, snap)

    def test_missing_app_and_wrong_service_list(self):
        with self.assertRaisesRegex(ValueError, "selection"):
            rec.backup(self.root, ["sonarr"])
        self.db.unlink()
        self.db.parent.rmdir()
        with self.assertRaisesRegex(ValueError, "Missing app"):
            rec.backup(self.root, ["plex"])

    def test_seerr_maps_one_request_database(self):
        self.compose.write_text("services:\n  overseerr:\n    image: test\n")
        (self.old / "overseerr").mkdir()
        (self.old / "overseerr" / "settings.json").write_text("{}")
        rec.import_legacy(self.root, self.old, ["seerr"])
        self.assertTrue((self.root / "seerr" / "settings.json").exists())
        self.assertTrue((self.old / "overseerr" / "settings.json").exists())
        self.compose.write_text("services:\n  overseerr:\n    image: test\n  jellyseerr:\n    image: test\n")
        with self.assertRaisesRegex(ValueError, "one request database"):
            rec.import_legacy(self.root, self.old, ["seerr"])

    def test_unrelated_project_restore_and_linked_backup_destination(self):
        snapshot = rec.backup(self.root, ["plex"])
        (self.root / ".env").write_text('COMPOSE_PROJECT_NAME="different"\nMEDIABOX_SERVICES="plex"\n')
        with self.assertRaisesRegex(ValueError, "another project"):
            rec.restore(self.root, snapshot)
        linked = self.home / "linked"
        linked.symlink_to(self.old)
        with self.assertRaisesRegex(ValueError, "unlinked"):
            rec.backup(self.root, ["plex"], linked)
