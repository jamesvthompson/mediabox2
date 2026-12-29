import http.server
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from lib import integrations as app


class Links(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.env = {"IP_ADDRESS": "127.0.0.1", "CLIENT_PASS": "test-only-secret",
                    "CLIENT_USER": "dummy-account", "PIAPASS": "test-only-vpn"}
        for name in ("sonarr", "radarr", "prowlarr", "sabnzbd"):
            folder = self.root / name
            folder.mkdir()
            if name == "sabnzbd":
                (folder / "sabnzbd.ini").write_text("[misc]\napi_key = " + "b" * 32)
            else:
                (folder / "config.xml").write_text("<ApiKey>" + "a" * 32 + "</ApiKey>")

    def test_public_dashboards_and_purge(self):
        modules, icons = self.root / "modules", self.root / "homer_assets/icons"
        modules.mkdir()
        icons.mkdir(parents=True)
        (icons / "sonarr.png").write_bytes(b"mock icon")
        for module, url in [("sonarr", "http://locip:8989"), ("plex", "http://locip:32400/web"),
                            ("private", "http://127.0.0.1:5555")]:
            (modules / (module + ".yml")).write_text(
                f'# homer_group: watch\n# homer_name: {module} "Title"\n'
                f'# homer_icon: assets/icons/{module}.png\n# homer_url: {url}\n')
        for dashboard, file, key in [("homer", "config.yml", "services"),
                                     ("dashy", "conf.yml", "sections")]:
            (modules / (dashboard + ".yml")).write_text("# homer_group:\n")
            app.dashboards(self.root, [dashboard, "sonarr", "plex", "private"], self.env)
            path = self.root / dashboard / file
            items = json.loads(path.read_text())[key][0]["items"]
            self.assertEqual(len(items), 2)
            self.assertEqual(items[0]["icon"], "fas fa-link")
            self.assertIn("sonarr.png", str(items[1]))
            self.assertNotIn("test-only", path.read_text())
            app.dashboards(self.root, [dashboard, "plex"], self.env)
            self.assertNotIn("sonarr", path.read_text())
        for f in ("env.txt", "mediaboxconfig.html", "ports.txt", "portmap.html"):
            (self.root / "homer" / f).write_text("private")
        app.dashboards(self.root, [], self.env)
        self.assertEqual({p.name for p in (self.root / "homer").iterdir()}, {"icons", "config.yml"})

    def test_public_directory_symlink_rejected(self):
        (self.root / "homer").symlink_to(self.root / "sonarr", target_is_directory=True)
        with self.assertRaises(ValueError):
            app.dashboards(self.root, [], self.env)

    def test_remote_ip_rejected_before_api_access(self):
        with patch.object(app, "_request") as call:
            for ip in ("0.0.0.0", "203.0.113.86", "hostname.invalid"):
                self.assertIn("Review:", app.connect(self.root, ["sonarr"], {"IP_ADDRESS": ip})[0])
            call.assert_not_called()

    def test_no_redirect_or_error_secrets(self):
        requests = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                requests.append(self.path)
                self.send_response(302)
                self.send_header("Location", "/should-not-receive-credentials")
                self.end_headers()
                self.wfile.write(b"private simulated error")

        with http.server.HTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with patch.dict(app._APPS, {"sonarr": (server.server_port, 3)}):
                    output = app.connect(self.root, ["sonarr"], self.env, apply=True)
            finally:
                server.shutdown()
                thread.join()
        self.assertEqual(requests, ["/api/v3/rootfolder"])
        self.assertIn("302", str(output))
        self.assertNotIn("private", str(output))

    def test_registration_preview_apply_and_second_run(self):
        rows, writes = {}, []

        def request(ip, name, key, endpoint, body=None):
            self.assertEqual(key, "a" * 32)
            data = rows.setdefault((name, endpoint), [])
            if endpoint.endswith("/schema"):
                if name == "prowlarr":
                    return [self.schema(k, ["prowlarrUrl", "baseUrl", "apiKey"])
                            for k in ("Sonarr", "Radarr")]
                return [self.schema("QBittorrent", ["host", "port", "username", "password"]),
                        self.schema("Sabnzbd", ["host", "port", "apiKey"])]
            if body is None:
                return data
            writes.append((name, endpoint, body))
            if not endpoint.endswith("/test"):
                data.append(body)

        selected = ["sonarr", "radarr", "prowlarr", "sabnzbd", "qbittorrentvpn"]
        with patch.object(app, "_request", request):
            preview = app.connect(self.root, selected, self.env)
            self.assertEqual(sum(x.startswith("Plan:") for x in preview), 8)
            self.assertEqual(writes, [])
            result = app.connect(self.root, selected, self.env, apply=True)
            self.assertEqual(sum(x.startswith("OK:") for x in result), 8)
            self.assertEqual(len(writes), 14)
            self.assertEqual(rows["radarr", "rootfolder"], [{"path": "/movies"}])
            self.assertEqual(rows["sonarr", "rootfolder"], [{"path": "/tv"}])
            self.assertEqual(rows["prowlarr", "applications"][0]["syncLevel"], "addOnly")
            self.assertIn("b" * 32, str(rows["radarr", "downloadclient"]))
            self.assertIn("test-only-secret", str(rows["sonarr", "downloadclient"]))
            self.assertNotIn("test-only-secret", str(result))
            self.assertNotIn("a" * 32, str(result))
            writes.clear()
            app.connect(self.root, selected, self.env, apply=True)
            self.assertEqual(writes, [])

    @staticmethod
    def schema(name, fields):
        return {"implementation": name, "fields": [{"name": s} for s in fields]}

    def test_existing_target_conflict_fails_closed(self):
        def call(endpoint, body=None):
            self.assertEqual(endpoint, "downloadclient")
            self.assertIsNone(body)
            return [{"name": "my own client", "implementation": "Deluge",
                     "fields": [{"name": "host", "value": "other"}]}]
        with self.assertRaises(app._Review):
            app._register(call, "downloadclient", "Deluge", "delugevpn",
                          {"host": "delugevpn", "port": 8112}, True)

    def test_failed_client_test_never_saves(self):
        def call(endpoint, body=None):
            if endpoint == "downloadclient/schema":
                return [self.schema("Deluge", ["host", "port", "password"])]
            if endpoint == "downloadclient/test":
                return {"errors": ["secret marker"]}
            self.assertIsNone(body)
            return []
        with self.assertRaises(app._Review) as check:
            app._register(call, "downloadclient", "Deluge", "delugevpn",
                          {"host": "delugevpn", "port": 8112, "password": "example"}, True)
        self.assertNotIn("secret marker", str(check.exception))


if __name__ == "__main__":
    unittest.main()
