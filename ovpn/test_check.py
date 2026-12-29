"""Exercise only local synthetic data. No provider credentials or network."""
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from ovpn import check


class Profiles(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve()
        self.target = root / "openvpn"
        self.source = root / "local"
        self.source.mkdir()
        self.config = self.source / "Test.ovpn"
        self.config.write_text("client\nremote test.invalid 1198\nremote-cert-tls server\n"
                               "auth-user-pass\nca test.crt\n")
        # First certificate from the local OS trust bundle. No private key.
        path = Path("/etc/ssl/certs/ca-certificates.crt")
        end = "-----END CERTIFICATE-----"
        (self.source / "test.crt").write_text(path.read_text().split(end)[0] + end + "\n")

    def test_import_then_revalidate(self):
        (self.source / "credentials.conf").write_text("must not copy")
        check.setup(self.target, self.source)
        self.assertEqual(2, len(check.validate(self.target)))
        self.assertFalse((self.target / "credentials.conf").exists())
        profile = self.target / self.config.name
        profile.write_text(self.config.read_text().replace("auth-user-pass",
                                                           "auth-user-pass credentials.conf"))
        check.validate(self.target)
        with self.assertRaises(ValueError):
            check.setup(self.target, self.source)
        self.assertIn("credentials.conf", profile.read_text())

    def test_reject_bad_inputs(self):
        initial = self.config.read_text()
        for extra in ["up script.sh", "auth-user-pass other-file", "crl-verify ../old.pem",
                      "remote-cert-tls client", "config child.conf", "crl-verify test.crt"]:
            self.config.write_text(initial + extra + "\n")
            with self.assertRaises(ValueError):
                check.setup(self.target, self.source)
            self.assertFalse(self.target.exists())
        self.config.write_text(initial)
        (self.source / "Other.ovpn").write_text(initial)
        with self.assertRaises(ValueError):
            check.validate(self.source)

    def archive(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            for file in self.source.iterdir():
                archive.write(file, file.name)
            archive.writestr("../discard", b"")
        data.seek(0)
        data.geturl = lambda: check.URL
        return data

    def test_choose_region(self):
        data = self.archive()
        with patch("urllib.request.urlopen", return_value=data), patch("builtins.input", return_value="1"):
            check.setup(self.target)
        self.assertEqual({f.name for f in self.target.iterdir()}, {"Test.ovpn", "test.crt"})

    def test_region_list_and_noninteractive_choice(self):
        with patch("urllib.request.urlopen", return_value=self.archive()), \
             patch.object(sys, "argv", ["check.py","--regions"]), patch("sys.stdout",new_callable=io.StringIO) as out:
            self.assertEqual(check.main(), 0)
            self.assertEqual(json.loads(out.getvalue()), ["Test"])
        self.assertFalse(self.target.exists())
        for region in ("TEST", "tEst.OVpn"):
            target = self.target / region
            with patch("urllib.request.urlopen", return_value=self.archive()), \
                 patch("builtins.input", side_effect=AssertionError), \
                 patch.object(sys,"argv",["check.py",str(target),"--setup","--region",region]), \
                 patch("sys.stdout",new_callable=io.StringIO):
                self.assertEqual(check.main(), 0)
            self.assertTrue((target / "Test.ovpn").is_file())
            with patch("urllib.request.urlopen", side_effect=AssertionError):
                check.setup(target, region="other")
            self.assertEqual(len(check.validate(target)), 2)

    def test_region_rejects_substrings_links_and_malformed_profiles(self):
        with patch("urllib.request.urlopen", side_effect=AssertionError):
            for value in ("../Test", "/Test", "--help", "test\n"):
                with self.assertRaises(ValueError):
                    check.setup(self.target, region=value)
        with patch("urllib.request.urlopen", return_value=self.archive()):
            with self.assertRaisesRegex(ValueError, "Unknown PIA region"):
                check.setup(self.target, region="Tes")
        self.config.write_text("up script.sh\n")
        with patch("urllib.request.urlopen", return_value=self.archive()):
            with self.assertRaisesRegex(ValueError, "Unsupported directive"):
                check.setup(self.target, region="Test")
        self.assertFalse(self.target.exists())

    def test_worker_never_overrides_existing_profile(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"lib"))
        self.addCleanup(sys.path.pop, 0)
        import engine
        env = dict(MB_STORAGE="{}", MB_REGION="Test")
        with patch.object(engine,"run") as run, patch.object(Path,"exists",return_value=True):
            engine.check_hardware(env, ["delugevpn"], setup=True, profile_root=self.target)
            self.assertEqual(run.call_args.args[0][-3:], ["--setup","--region","Test"])
            with self.assertRaisesRegex(ValueError, "Choose a PIA"):
                engine.check_hardware(dict(MB_STORAGE="{}"), ["delugevpn"], setup=True, profile_root=self.target)
        folder = self.target/"delugevpn/config/openvpn"
        folder.mkdir(parents=True)
        (folder/"saved.ovpn").touch()
        with patch.object(engine,"run") as run, patch.object(Path,"exists",return_value=True):
            engine.check_hardware(env, ["delugevpn"], setup=True, profile_root=self.target)
            self.assertEqual(run.call_args.args[0][-1], str(folder))


if __name__ == "__main__":
    unittest.main()
