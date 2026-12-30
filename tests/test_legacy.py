"""Fixtures for the original tom472/mediabox installer. No shell or Compose evaluation."""
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
import engine
import legacy
import project
import recovery
import settings
import worker


# Service inventory from tom472/mediabox docker-compose.yml at 4b411469fd6719c653761c03d60eb11facb222bc.
UPSTREAM = """
bazarr couchpotato arch-delugevpn dozzle duplicati emby filebrowser flaresolverr
glances headphones homer jackett jellyfin lidarr maintainerr metube minio netdata
nzbget nzbhydra2 ombi seerr plex portainer prowlarr radarr requestrr sickchill sonarr
speedtest sqlitebrowser tdarr tdarr-node tautulli tubesync watchtower
""".split()


class Legacy(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name).resolve()
        self.old, self.new = home / "mediabox", home / "new"
        self.old.mkdir()
        self.new.mkdir()
        for name in ("TV Shows", "Movies", "MP3", "misc", "completed"):
            (self.old / "content" / name).mkdir(parents=True)
        self.env = self.old / ".env"
        self.env.write_text(
            "### M E D I A B O X\nPUID=1000\nPGID=1000\nLOCALUSER=fixture\n"
            "PMSTAG=plexpass\nCIDR_ADDRESS=192.168.0.0/24\nTZ=America/Detroit\n"
            "DLDIR=content\nTVDIR=content/TV Shows\nMOVIEDIR=content/Movies\n"
            "MUSICDIR=content/MP3\nMISCDIR=content/misc\n"
            "PIAUNAME=original\nPIAPASS=quoted$=value\nNZBGETPASS=unused\n"
        )
        self.compose = self.old / "docker-compose.yml"
        self.services(UPSTREAM)
        self.apps = settings.catalog()
        self.defaults = settings.defaults(self.new, "192.168.0.55", "192.168.0.0/24")
        docker = patch.object(legacy.subprocess, "run")
        self.ps = docker.start()
        self.addCleanup(docker.stop)
        self.ps.return_value.stdout = ""

    def services(self, names):
        self.compose.write_text("# Mediabox\nservices:\n\n" + "".join(
            f"  # {name}\n  {name}:\n    image: unused\n    environment:\n      - TEST=1\n\n"
            for name in names))

    def test_optional_sabnzbd_import(self):
        self.services(["sabnzbd", "homer"])
        cfg = self.old / "sabnzbd" / "sabnzbd.ini"
        cfg.parent.mkdir()
        cfg.write_text("[misc]\n")
        info = recovery.inspect_legacy(self.old)
        self.assertEqual(info["targets"], ["sabnzbd"])
        self.assertEqual(recovery.import_legacy(self.new, self.old), ["sabnzbd"])
        self.assertEqual((self.new / "sabnzbd" / cfg.name).read_text(), cfg.read_text())

    def test_upstream_inventory_and_offline_copy(self):
        info = recovery.inspect_legacy(self.old)
        self.assertEqual(info["manual"], ["homer", "minio"])
        self.assertEqual(len(info["targets"]), 34)
        self.assertEqual(set(info["targets"]), legacy.TARGETS - {"sabnzbd"})
        for name in info["services"]:
            if name not in legacy.NO_FOLDER:
                folder = self.old / name
                folder.mkdir()
                (folder / "sentinel").write_text(name)
        (self.old / "content/Movies/movie").write_text("leave in place")
        expected = {p: p.read_bytes() for p in self.old.rglob("*") if p.is_file()}
        env = self.defaults.copy()
        ids = project.legacy_env(info, env, self.apps)
        self.assertEqual(settings.resolve(ids, self.apps), ids)
        self.assertEqual(env["PIAPASS"], "quoted$=value")
        self.assertEqual(env["PMSTAG"], "beta")
        self.assertEqual(env["TVDIR"], str(self.old / "content/TV Shows"))
        self.assertEqual(env["MOVIEDIR"], str(self.old / "content/Movies"))
        self.assertEqual(env["TZ"], "America/Detroit")
        self.assertEqual(env["IP_ADDRESS"], "192.168.0.55")
        self.assertNotIn("NZBGETPASS", env)
        self.assertTrue(env["SPEEDTEST_KEY"].startswith("base64:"))
        env.update(MEDIABOX_SERVICES=" ".join(ids), DUPLICATI_PASS="fixture",
                   DUPLICATI_KEY="fixture", TDARR_ADMIN_PASS="fixture", SQLITE_PASS="fixture")
        project.finish_config(env, ids, self.apps, self.new, "import")
        copied = recovery.import_legacy(self.new, self.old, ids)
        self.assertEqual(len(copied), 30)
        self.assertEqual(set(copied), {p.name for p in self.new.iterdir()})
        for name in copied:
            self.assertEqual((self.new / name / "sentinel").read_text(), name)
        self.assertEqual(expected, {p: p.read_bytes() for p in self.old.rglob("*") if p.is_file()})
        for call in self.ps.call_args_list:
            self.assertEqual(call.args[0][:3], ["docker", "ps", "--format"])

    def test_retired_dashboards_are_reported_but_never_selectable(self):
        self.services(["homer", "dashy"])
        info = recovery.inspect_legacy(self.old)
        self.assertEqual(info["manual"], ["homer", "dashy"])
        self.assertEqual(info["targets"], [])
        with self.assertRaisesRegex(ValueError, "Choose at least one"):
            project.legacy_env(info, self.defaults, self.apps)
        self.services(["homer", "jellyfin", "dashy"])
        info = recovery.inspect_legacy(self.old)
        self.assertEqual(info["manual"], ["homer", "dashy"])
        self.assertEqual(project.legacy_env(info, self.defaults, self.apps), ["jellyfin"])
        for name in info["manual"]:
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "recognized legacy"):
                legacy.selection(info, ["jellyfin", name])

    def test_selected_subset_never_inherits_unrelated_credentials(self):
        self.services(["jellyfin", "arch-delugevpn", "unknown-sidecar", "minio"])
        info = recovery.inspect_legacy(self.old)
        self.assertEqual(info["manual"], ["unknown-sidecar", "minio"])
        with self.assertRaisesRegex(ValueError, "Unmapped"):
            project.legacy_env(info, self.defaults, self.apps)
        for invalid in ([], ["minio"], ["plex"], ["jellyfin"] * 2, "jellyfin", [["nested"]]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                project.legacy_env(info, self.defaults, self.apps, invalid)
        ids = project.legacy_env(info, self.defaults, self.apps, ["jellyfin"])
        self.assertEqual(ids, ["jellyfin"])
        self.assertNotIn("PIAPASS", self.defaults)
        self.assertEqual(self.defaults["PMSTAG"], "latest")
        (self.old / "jellyfin").mkdir()
        self.assertEqual(recovery.import_legacy(self.new, self.old, ids), ids)
        self.assertEqual([p.name for p in self.new.iterdir()], ids)

    def test_only_selected_apps_need_their_original_disks(self):
        offline = self.old / "content/TV Shows"
        offline.rmdir()
        info = recovery.inspect_legacy(self.old)
        with patch.dict(os.environ, MB_ROOTS=json.dumps([str(self.old / "content")])):
            for name in ("dozzle", "sonarr"):
                env = dict(self.defaults, MEDIABOX_SERVICES=name, MB_STORAGE="{}")
                ids = project.legacy_env(info, env, self.apps, [name])
                self.assertEqual(env["TVDIR"], str(offline))
                if name == "dozzle":
                    project.finish_config(env, ids, self.apps, self.new, "import")
                else:
                    with self.assertRaisesRegex(ValueError, "Check legacy path"):
                        project.finish_config(env, ids, self.apps, self.new, "import")
                self.assertFalse(offline.exists())

    def test_aliases_do_not_require_retired_templates(self):
        self.services(["jellyseerr"])
        (self.old / "jellyseerr").mkdir()
        (self.old / "jellyseerr/db").write_bytes(b"requests")
        with patch.object(recovery, "SOURCE", self.new):
            info = recovery.inspect_legacy(self.old)
            self.assertEqual(project.legacy_env(info, self.defaults, {"seerr": {}}), ["seerr"])
            self.assertEqual(recovery.import_legacy(self.new, self.old), ["seerr"])
        self.assertEqual((self.new / "seerr/db").read_bytes(), b"requests")
        self.services(["seerr", "overseerr"])
        with self.assertRaisesRegex(ValueError, "one request database"):
            project.legacy_env(recovery.inspect_legacy(self.old), self.defaults, self.apps)

    def test_recheck_detects_source_changes(self):
        first = recovery.inspect_legacy(self.old)
        self.env.write_text(self.env.read_text().replace("plexpass", "public"))
        second = recovery.inspect_legacy(self.old)
        self.assertNotEqual(first["fingerprint"], second["fingerprint"])
        self.services(["plex"])
        self.assertNotEqual(second["fingerprint"], recovery.inspect_legacy(self.old)["fingerprint"])

    def test_change_during_image_pull_or_staging_never_publishes_legacy_data(self):
        self.services(["sonarr"])
        database = self.old / "sonarr" / "sonarr.db"
        database.parent.mkdir()
        database.write_bytes(b"original database")
        self.addCleanup(settings.PROJECT.reset, settings.PROJECT.set(self.new))
        original = self.env.read_bytes()
        copy = recovery._copy
        for stage, change in (("pull", "settings"), ("pull", "storage"),
                              ("copy", "settings"), ("copy", "storage"), ("copy", "restart")):
            with self.subTest(stage=stage, change=change):
                self.env.write_bytes(original)
                self.ps.return_value.stdout = ""
                info = recovery.inspect_legacy(self.old)
                env = dict(self.defaults, MEDIABOX_SERVICES="sonarr", MB_STORAGE="{}")
                project.legacy_env(info, env, self.apps)
                plan = dict(origin=str(self.old), legacyRevision=info["fingerprint"], env=env,
                            expires=time.monotonic()+60, signature=worker.signature(), metadata=False,
                            mounts={"disk": "approved"}, refresh=[])

                def interrupt():
                    if change == "settings":
                        self.env.write_bytes(original + b"# edited during import\n")
                    elif change == "restart":
                        self.ps.return_value.stdout = f"other\t{self.old}\n"
                    else:
                        mounts.return_value = {"disk": "changed"}

                def pull(model, output, *args):
                    image = {"image": "sonarr@sha256:" + "a"*64}
                    output.write_text(json.dumps({"services": {"sonarr": image}}))
                    if stage == "pull":
                        interrupt()

                def staged(*args):
                    records = copy(*args)
                    if stage == "copy":
                        interrupt()
                    return records

                with patch.object(worker, "HOST", env["IP_ADDRESS"]), \
                        patch.object(worker, "addresses", return_value={env["IP_ADDRESS"]: env["CIDR_ADDRESS"]}), \
                        patch.object(engine, "check_project"), \
                        patch.object(engine, "mount_ids", return_value=plan["mounts"]) as mounts, \
                        patch.object(engine.Stack, "model", return_value={"sonarr": {}}), \
                        patch.object(engine.Stack, "lock_images", side_effect=pull), \
                        patch.object(recovery, "_copy", side_effect=staged) as copied, \
                        patch.object(engine, "prepare_paths") as prepare, \
                        self.assertRaisesRegex(ValueError, "Storage changed" if change == "storage" else "Legacy project changed"):
                    worker.apply(plan)
                self.assertEqual(copied.call_count, int(stage == "copy"))
                prepare.assert_not_called()
                self.assertEqual(list(self.new.iterdir()), [])
                self.assertEqual(database.read_bytes(), b"original database")
                self.assertEqual(self.env.read_bytes(), original + (b"# edited during import\n" if change == "settings" else b""))

    def test_malformed_or_duplicate_headings_never_silently_drop_a_service(self):
        for text in ("services:\n  plex:\n  plex:\n", "services:\n  plex:\nservices:\n  sonarr:\n",
                     "services:\n  plex:\n  <<: *other\n", "services:\n  plex:\n  ../backup:\n"):
            self.compose.write_text(text)
            with self.subTest(text=text), self.assertRaises(ValueError):
                recovery.inspect_legacy(self.old)
        self.ps.assert_not_called()

    def test_catalog_folder_policy_stays_in_sync(self):
        # A new shared/stateless service needs an explicit snapshot decision.
        for name in self.apps:
            text = (settings.SOURCE / "modules" / (name + ".yml")).read_text()
            with self.subTest(name=name):
                own = re.search(r"\./" + re.escape(name) + r"[/:]", text)
                self.assertEqual(bool(own), name not in recovery.NO_DIRECTORY)
