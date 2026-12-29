import http.server
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from lib import integrations as app
from lib import settings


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

    def test_catalog_dashboards_only_publish_selected_lan_targets(self):
        source = Path(__file__).resolve().parents[1]
        (self.root / "modules").symlink_to(source / "modules", target_is_directory=True)
        env = dict(self.env, IP_ADDRESS="192.0.2.45")
        for service, meta in settings.catalog(source).items():
            for dashboard, file, key in (("homer", "config.yml", "services"),
                                         ("dashy", "conf.yml", "sections")):
                if service in {"homer", "dashy"} and service != dashboard:
                    continue
                with self.subTest(service=service, dashboard=dashboard):
                    app.dashboards(self.root, [service, dashboard], env)
                    config = (self.root / dashboard / file).read_text()
                    urls = [item["url"] for section in json.loads(config)[key] for item in section["items"]]
                    expected = meta.get("homer_url", "")
                    self.assertEqual(urls, [expected.replace("locip", env["IP_ADDRESS"])] if expected else [])
                    self.assertNotIn("test-only", config)
                    self.assertNotIn("127.0.0.1", config)
                    if expected:
                        fragment = (source / "modules" / (service + ".yml")).read_text()
                        self.assertIn("${IP_ADDRESS}:" + meta["port"] + ":", fragment)
                        self.assertIn("locip:" + meta["port"], expected)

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

    def test_multiple_client_instances_are_checked_before_reporting_conflict(self):
        def call(endpoint, body=None):
            self.assertEqual(endpoint, "downloadclient")
            self.assertIsNone(body)
            return [{"name": name, "implementation": "Deluge",
                     "fields": [{"name": "host", "value": name}, {"name": "port", "value": 8112}]}
                    for name in ("other", "delugevpn")]
        status = app._register(call, "downloadclient", "Deluge", "delugevpn",
                               {"host": "delugevpn", "port": 8112, "password": None}, True)
        self.assertIn("matching entry already present", status)

    def test_only_chosen_client_receives_credentials(self):
        calls = []
        saved = []
        def request(ip, name, key, endpoint, body=None):
            if endpoint == "rootfolder":
                return [{"path": "/tv"}]
            if endpoint == "downloadclient/schema":
                calls.append(endpoint)
                return [self.schema("Deluge", ["host", "port", "password"])]
            if endpoint == "downloadclient" and body is None:
                return saved
            self.assertEqual(app._field_map(body)["host"]["value"], "delugevpn")
            self.assertEqual(app._field_map(body)["password"]["value"], self.env["CLIENT_PASS"])
            if endpoint == "downloadclient":
                saved.append(body)

        selected = ["sonarr", "delugevpn", "nzbget"]
        with patch.object(app, "_request", request):
            preview = app.connect(self.root, selected, {"IP_ADDRESS": "127.0.0.1"})
            self.assertEqual(sum(s.startswith("Plan:") for s in preview), 2)
            self.assertEqual(calls, [])
            result = app.connect(self.root, selected, dict(self.env, CLIENT_ID="delugevpn"), apply=True)
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(saved), 1)
        self.assertTrue(any(s.startswith("Next: sonarr to nzbget ") for s in result))
        self.assertNotIn("Review:", str(result))
        self.assertNotIn(self.env["CLIENT_PASS"], str(result))

    def test_guidance_is_scoped_to_selection_with_internal_ports(self):
        for server, endpoint, movies in (("emby", "emby:8096", "/data/movies"),
                                         ("jellyfin", "jellyfin:8096", "/media/movies"),
                                         ("plex", "plex:32400", "/data/movies")):
            hints = list(app.next_steps([server, "seerr", "radarr", "sabnzbd"]))
            self.assertTrue(all(s.startswith("Next:") for s in hints))
            for expected in (endpoint, movies, "radarr:7878", "/data/incomplete", "/data/completed"):
                self.assertIn(expected, str(hints))
            for unrelated in ("sonarr:8989", "8696", "VPN", "Lidarr"):
                self.assertNotIn(unrelated, str(hints))
        self.assertEqual(list(app.next_steps(["homer"])), [])

    def test_unavailable_api_key_is_a_review_not_a_reminder(self):
        (self.root / "sonarr" / "config.xml").unlink()
        result = app.connect(self.root, ["sonarr", "jellyfin"], self.env)
        self.assertTrue(result[0].startswith("Review:"))
        self.assertTrue(result[-1].startswith("Next:"))

    def test_web_guidance_and_registered_folders_share_layout(self):
        env = dict(self.env, TVDIR='/srv/media/TVShows', MOVIEDIR='/srv/media/Family Films',
                   MUSICDIR='/srv/media/MP3', MB_STORAGE=json.dumps(dict(
                       optimized=True, enabledPaths=['MOVIEDIR'], extra={'MOVIEDIR':['/mnt/films']})))
        selected = ['sonarr', 'radarr', 'lidarr', 'jellyfin', 'sabnzbd']
        rows = {'sonarr': [], 'radarr': []}

        def request(ip, name, key, endpoint, body=None):
            if endpoint == 'rootfolder':
                if body:
                    rows[name].append(body)
                return rows[name]
            self.assertEqual(endpoint, 'downloadclient')
            return [dict(implementation='Sabnzbd',name='test',
                         fields=[dict(name='host', value='sabnzbd'),dict(name='port', value=8080)])]

        with patch.object(app, '_request', request), patch.object(app.socket, 'socket'):
            preview = app.connect(self.root, selected, env)
            self.assertEqual(rows, {'sonarr': [], 'radarr': []})
            applied = app.connect(self.root, selected, env, apply=True)
        self.assertEqual(rows, {'sonarr':[{'path':'/data/TVShows'}], 'radarr':[{'path':'/data/Family Films'}]})
        for result in (preview, applied):
            self.assertEqual([line for line in result if line.startswith('Next:')], list(app.next_steps(selected, env)))
            for path in ('/data/TVShows','/data/Family Films','/data/MP3','/media/movies-2',
                         '/data/downloads/completed','/data/downloads/incomplete'):
                self.assertIn(path, str(result))
            for path in ('/media/tv','/media/music','/media/misc','/data/completed','/srv/','/mnt/'):
                self.assertNotIn(path, str(result))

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
