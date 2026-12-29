"""Exercise only local synthetic data. No provider credentials or network."""
import io
from pathlib import Path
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

    def test_choose_region(self):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            for file in self.source.iterdir():
                archive.write(file, file.name)
            archive.writestr("../discard", b"")
        data.seek(0)
        data.geturl = lambda: check.URL
        with patch("urllib.request.urlopen", return_value=data), patch("builtins.input", return_value="1"):
            check.setup(self.target)
        self.assertEqual({f.name for f in self.target.iterdir()}, {"Test.ovpn", "test.crt"})


if __name__ == "__main__":
    unittest.main()
