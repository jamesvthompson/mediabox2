"""Release advisories use only public catalog sources and never gate an install."""
from concurrent.futures import Future
from pathlib import Path
import sys
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'lib'))
import releases
import settings
import worker


class ReleaseChecks(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(releases.CACHE, clear=True))
        self.enterContext(patch.dict(releases.ARCHIVED))
        self.enterContext(patch.dict(releases.ARCHIVE_CHECKS, clear=True))

    def test_admin_catalog_only(self):
        self.assertEqual(set(releases.SOURCES), set(worker.PUBLIC))
        with patch.object(releases, 'statuses', return_value={}) as status:
            for role, args in [('household', 'apps=plex'), (None, 'apps=plex'),
                               ('admin', 'apps=plex&stack=other'), ('admin', 'apps=plex&apps=emby'),
                               ('admin', 'apps=plex,plex'), ('admin', 'apps=plex,'),
                               ('admin', 'apps=https://example.com'), ('admin', 'apps=noncatalog')]:
                with self.subTest(role=role, args=args), self.assertRaises(ValueError):
                    worker.dispatch('GET', '/api/releases?'+args, role, {})
            status.assert_not_called()
            reply = worker.dispatch('GET', '/api/releases?apps=plex%2Cemby', 'admin', {})
            status.assert_called_once_with(['plex', 'emby'])
            self.assertEqual(reply, {'apps':{}})

    def test_published_date_and_cache(self):
        data = dict(published_at='2024-02-26T14:00:00Z', created_at='2023-04-01T00:00:00Z',
                    html_url='https://example.com/should-not-be-used')
        with patch.object(releases, 'fetch', return_value=data) as fetch:
            first = releases.statuses(['jellyfin'])
            self.assertEqual(first['jellyfin'], dict(date='2024-02-26', kind='release',
                source='https://github.com/jellyfin/jellyfin/releases', archived=False))
            self.assertEqual(first, releases.statuses(['jellyfin']))
            fetch.assert_any_call('api.github.com', '/repos/jellyfin/jellyfin/releases/latest')
            fetch.assert_called_with('api.github.com', '/repos/jellyfin/jellyfin')
            self.assertEqual(fetch.call_count, 2)
            expires, task = releases.CACHE['jellyfin']
            releases.CACHE['jellyfin'] = (expires-86401, task)
            self.assertEqual(first, releases.statuses(['jellyfin']))
            self.assertEqual(fetch.call_count, 4)
            self.assertTrue(releases.lookup('overseerr')['archived'])
            self.assertFalse(releases.lookup('minio')['archived'])

    def test_fresh_archive_flag_and_offline_fallback(self):
        with patch.object(releases, 'fetch', return_value={'archived':True}):
            self.assertTrue(releases.statuses(['sonarr'])['sonarr']['archived'])
        with patch.object(releases, 'fetch', return_value={}):
            self.assertTrue(releases.refresh('sonarr', True)['archived'])
        with patch.object(releases, 'fetch', return_value={'archived':False}):
            self.assertFalse(releases.refresh('sonarr', True)['archived'])

    def test_plex_and_actual_image_tag(self):
        with patch.object(releases, 'fetch', return_value={'computer':{'Linux':{'release_date':1704067200}}}):
            info = releases.lookup('plex')
            self.assertEqual((info['date'], info['kind']), ('2024-01-01', 'release'))
        with patch.object(releases, 'fetch', side_effect=[
                dict(prerelease=True, published_at='2025-01-02T01:00:00Z'),
                dict(tag_last_pushed='2024-09-05T11:10:57.32Z')]) as fetch:
            info = releases.lookup('emby')
            self.assertEqual((info['date'], info['kind']), ('2024-09-05', 'image'))
            fetch.assert_called_with('hub.docker.com', '/v2/namespaces/linuxserver/repositories/emby/tags/latest')

    def test_offline_malformed_or_redirect(self):
        with patch.object(releases.http.client, 'HTTPSConnection') as factory:
            conn = factory.return_value
            response = conn.getresponse.return_value
            for code, data in [(302, b'{}'), (200, b'invalid'), (200, b'[]'),
                               (200, b'{"published_at":"9999-02-01T00:00:00Z"}'),
                               (200, b'x'*(releases.LIMIT+1))]:
                response.status, response.read.return_value = code, data
                self.assertEqual(releases.lookup('autobrr'), releases.unknown('autobrr'))
            conn.request.side_effect = TimeoutError()
            self.assertEqual(releases.lookup('plex'), releases.unknown('plex'))
            factory.assert_called_with('hub.docker.com', timeout=3)

    def test_slow_request_is_reused_and_returns_unknown(self):
        pending = Future()
        with patch.object(releases.POOL, 'submit', return_value=pending) as submit, \
             patch.object(releases, 'wait', return_value=(set(), {pending})):
            for _ in range(2):
                self.assertEqual(releases.statuses(['plex'])['plex'], releases.unknown('plex'))
            submit.assert_called_once()

    def test_admin_only_bindings_and_exclusive_pairs(self):
        env = settings.defaults(settings.ROOT, '192.168.1.2', '192.168.1.0/24')
        with patch.object(worker.project, 'current', return_value=None), \
             patch.object(worker, 'initial', return_value=env), \
             patch.object(worker.volumes, 'drives', return_value=[]), \
             patch.object(worker.hardware, 'available', return_value=[]), \
             patch.object(releases, 'fetch') as fetch:
            state = worker.state()
            fetch.assert_not_called()
        self.assertEqual(state['exclusive'], settings.EXCLUSIVE)
        ports = {item['id']:item['published'] for item in state['apps']}
        self.assertEqual(ports['nzbget'], ['lan:6789/tcp'])
        self.assertEqual(ports['sabnzbd'], ['lan:8085/tcp'])
        self.assertIn(('seerr','overseerr'), state['exclusive'])
        self.assertEqual(ports['seerr'], ['lan:5055/tcp'])
        self.assertEqual(ports['overseerr'], ['local:5055/tcp'])
        self.assertEqual(ports['minio'], ['local:9000/tcp','local:9001/tcp'])
        self.assertEqual(len(ports['plex']), 9)
        self.assertIn('lan:1900/udp', ports['plex'])
        self.assertEqual(ports['tdarr-node'], [])
        self.assertNotIn('published', worker.application('jellyfin', env, {}, household=True))
