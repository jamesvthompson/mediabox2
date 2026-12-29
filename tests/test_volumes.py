"""Storage fixture tests use temporary folders and a synthetic host mount table."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'lib'))
import first_run
import volumes as v


class Storage(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.project = self.home/'project'
        self.project.mkdir()
        self.root = self.project/'content'
        self.disk = self.home/'Media drive'
        self.disk.mkdir()
        self.info = self.home/'mountinfo'
        self.uuids = self.home/'by-uuid'
        dev = self.home.stat().st_dev
        self.dev = f'{os.major(dev)}:{os.minor(dev)}'
        self.mount('/', '/dev/system')
        self.approve(self.disk)
        patches = patch.multiple(v, ROOT=self.project, HOSTINFO=self.info, UUIDS=self.uuids)
        patches.start()
        self.addCleanup(patches.stop)
        self.env = {key: str(self.root/name) for key,name in v.PATHS.items()}
        self.choose('plex', enabledPaths=['MOVIEDIR'])

    def approve(self, *paths):
        env = patch.dict(os.environ, MB_ROOTS=json.dumps(list(map(str,paths))))
        env.start()
        self.addCleanup(env.stop)

    def mount(self, path, source, fs='ext4', flags='rw', dev=None):
        target = str(path).replace(' ',r'\040')
        with self.info.open('a') as file:
            print(f'1 0 {dev or self.dev} / {target} {flags} - {fs} {source} {flags}',file=file)

    def choose(self, names, **opts):
        self.names = names.split()
        self.env.update(MEDIABOX_SERVICES=names, MB_STORAGE=json.dumps(opts))

    def prepare(self):
        v.prepare(dict.fromkeys(self.names, {}), self.env)

    def binds(self, name):
        fragment = v.override(self.env,[name])
        self.assertIn("restart: 'no'",fragment)
        specs = json.loads(fragment.split('!override ')[1])
        self.assertTrue(any(isinstance(item,str) and item.startswith('./') for item in specs))
        return {b['target']: b for b in specs if isinstance(b,dict)}

    def test_cloud_pair_exposes_only_the_dedicated_folder(self):
        self.choose('syncthing filebrowser-quantum')
        self.env['MB_PORTS'] = '{"filebrowser-quantum":8012}'
        pair = v.override(self.env, self.names)
        self.assertIn('source: ./syncthing/Shared, target: /srv/Shared',pair)
        self.assertIn('127.0.0.1:8012:80',pair)
        self.assertNotIn('/srv/Shared',v.override(self.env,['filebrowser-quantum']))
        self.assertTrue(any('Deletions' in warning for warning in v.warnings(self.env)))
        self.assertIn('/var/syncthing/Shared',first_run.setup_tip('syncthing',self.env))
        self.assertEqual(v.mount_ids(self.env),{})
        self.prepare()
        target = self.project/'filebrowser-quantum/shared/Shared'
        self.assertTrue(target.is_dir())
        (target/'existing').write_text('keep this')
        with self.assertRaisesRegex(ValueError,'Move files'):
            self.prepare()
        self.assertEqual((target/'existing').read_text(),'keep this')
        self.choose('filebrowser-quantum')
        self.prepare()

    def test_catalog_all_media_consumers(self):
        for module in (v.SOURCE/'modules').glob('*.yml'):
            if '# variant-of:' in module.read_text():
                continue
            self.choose(module.stem)
            with self.subTest(module=module.name):
                if 'DIR}' in module.read_text():
                    binds = self.binds(module.stem)
                    self.assertTrue(binds)
                    for item in binds.values():
                        self.assertFalse(item['bind']['create_host_path'])
                    self.assertTrue(v.mount_ids(self.env))
                else:
                    self.assertEqual(v.override(self.env,self.names),'')
                    self.assertEqual(v.mount_ids(self.env),{})
        self.env.pop('MB_STORAGE')
        self.assertEqual(v.override(self.env,['plex']),'')

    def test_storage_follows_services_only(self):
        self.choose('uptimekuma')
        self.prepare()
        self.assertFalse(self.root.exists())
        self.choose('audiobookshelf komga')
        self.prepare()
        self.assertEqual({p.name for p in self.root.iterdir()}, {'misc'})
        self.assertEqual({p.name for p in (self.root/'misc').iterdir()}, {'books','podcasts','audiobooks'})
        self.choose('sonarr')
        self.prepare()
        self.assertTrue((self.root/'downloads/completed').is_dir())
        self.assertFalse((self.root/'downloads/incomplete').exists())

    def test_playback_locations_read_only_on_players_only(self):
        self.choose('plex jellyfin emby radarr',enabledPaths=['MOVIEDIR'],extra={'MOVIEDIR':[str(self.disk)]})
        for name in ('plex','emby','jellyfin'):
            target = '/media/movies' if name == 'jellyfin' else '/data/movies'
            binds = self.binds(name)
            self.assertEqual(set(binds), {target,target+'-2'})
            self.assertEqual(binds[target+'-2']['source'], str(self.disk))
            self.assertTrue(all(b['read_only'] for b in binds.values()))
        self.assertEqual(set(self.binds('radarr')), {'/movies','/data/completed'})
        self.assertEqual(v.used(self.env,self.names),{'DLDIR','MOVIEDIR'})
        self.prepare()
        self.assertFalse((self.root/'music').exists())

    def test_parent_downloads_never_expose_libraries(self):
        self.env.update(DLDIR=str(self.disk),MOVIEDIR=str(self.disk/'existing movies'))
        self.choose('sabnzbd radarr')
        binds = self.binds('sabnzbd')
        self.assertEqual(set(binds),{f'/{p}/{s}' for p in ('data','downloads') for s in ('completed','incomplete')})
        self.assertNotIn(str(self.disk),{b['source'] for b in binds.values()})
        self.assertIn('queue',v.warnings(self.env)[0])
        self.prepare()
        self.env['MOVIEDIR'] = str(self.disk/'completed/movies')
        with self.assertRaisesRegex(ValueError,'separate'):
            self.prepare()

    def test_setup_tips_match_enabled_player_binds(self):
        self.choose('jellyfin plex emby', enabledPaths=['MOVIEDIR'],
                    extra={'MOVIEDIR':[str(self.disk),str(self.disk/'Films')],
                           'TVDIR':[str(self.disk/'TV Shows')]})
        for name in self.names:
            with self.subTest(name=name):
                targets = set(self.binds(name))
                self.assertEqual(set(v.player_paths(self.env, name)), targets)
                tip = first_run.setup_tip(name, self.env)
                self.assertTrue(all(target in tip for target in targets))
                self.assertNotRegex(tip, r'/tv|/music|/misc')
                self.assertNotIn(str(self.disk),tip)
        self.choose('plex', enabledPaths=[])
        tip = first_run.setup_tip('plex', self.env)
        self.assertIn('Storage', tip)
        self.assertNotIn('/', tip)

    def test_setup_tips_follow_queue_and_manager_paths(self):
        self.env.update(TVDIR=str(self.root/'TV Shows'), MOVIEDIR=str(self.root/'Movies'),
                        MUSICDIR=str(self.root/'MP3'))
        for optimized in (False, True):
            self.choose('sonarr radarr lidarr', optimized=optimized)
            for name,key in v.MANAGERS.items():
                path = '/data/'+Path(self.env[key]).name if optimized else '/'+v.PATHS[key]
                self.assertIn(path, first_run.setup_tip(name, self.env))
            queue = '/data/downloads' if optimized else '/data'
            for name in v.CLIENTS:
                self.assertIn(queue, self.binds(name))
                tip = first_run.setup_tip(name, self.env)
                self.assertIn(queue+'/completed', tip)
                self.assertIn(queue+'/incomplete', tip)
            for name in ('sickchill','headphones','couchpotato'):
                self.assertIn(queue+'/completed', self.binds(name))
                self.assertIn(queue+'/completed', first_run.setup_tip(name, self.env))
        for name in first_run.TIPS:
            self.assertNotIn('mediabox.sh', first_run.setup_tip(name, self.env))

    def test_optimized_managers_and_hardlink_probe(self):
        self.choose('sonarr radarr lidarr qbittorrentvpn',optimized=True)
        self.env['TVDIR'] = str(self.root/'TV Shows')
        for name in v.MANAGERS:
            binds = self.binds(name)
            self.assertEqual(set(binds),{'/data'})
            self.assertEqual(binds['/data']['source'],str(self.root))
        self.assertEqual(v.manager_path(self.env,'TVDIR'),'/data/TV Shows')
        self.assertEqual(set(self.binds('qbittorrentvpn')),{'/data/downloads'})
        preview = v.mount_ids(self.env)
        self.assertFalse(self.root.exists())
        self.prepare()
        self.assertEqual(v.mount_ids(self.env,preview),preview)
        with patch.object(os,'link',side_effect=OSError('cross-device')):
            with self.assertRaisesRegex(ValueError,'Hardlinks'):
                self.prepare()
        self.assertFalse(list((self.root/'downloads/completed').iterdir()))
        self.assertFalse(list((self.root/'TV Shows').iterdir()))
        self.mount(self.root/'music','/dev/other')
        with self.assertRaisesRegex(ValueError,'one filesystem'):
            self.prepare()

    def test_optimized_rejects_broad_or_mixed_storage(self):
        self.choose('radarr',optimized=True)
        self.env['MOVIEDIR'] = str(self.disk/'movies')
        with self.assertRaisesRegex(ValueError,'beside'):
            v.mount_ids(self.env)
        self.env.update(DLDIR=str(self.project/'downloads'),MOVIEDIR=str(self.project/'movies'))
        with self.assertRaisesRegex(ValueError,'approved'):
            v.mount_ids(self.env)

    def test_browse_bounded_no_links_or_hidden_files(self):
        (self.disk/'folder').mkdir()
        (self.disk/'.secrets').mkdir()
        (self.disk/'redirect').symlink_to(self.project)
        self.assertEqual(v.browse()['folders'],[str(self.root),str(self.disk)])
        self.assertEqual(v.browse(str(self.disk))['folders'],[str(self.disk/'folder')])
        self.assertEqual(v.browse(str(self.disk/'folder'))['parent'],str(self.disk))
        self.assertEqual(v.browse(str(self.disk))['parent'],'')
        for value in [self.project, self.disk/'..', self.disk/'redirect', self.disk/'.secrets',
                      self.disk/'$HOME', self.disk/'a:b', '/etc', '/']:
            with self.subTest(path=value):
                with self.assertRaises(ValueError):
                    v.browse(str(value))
                self.env['MOVIEDIR'] = str(value)
                with self.assertRaises(ValueError):
                    self.prepare()
        self.assertFalse(self.root.exists())

    def test_mount_uuid_and_missing_subdirectory(self):
        self.uuids.mkdir()
        (self.uuids/'uuid-original').symlink_to('../../sdb')
        self.mount(self.disk,'/dev/sdb')
        self.env['MOVIEDIR'] = str(self.disk/'movies')
        self.prepare()
        saved = v.mount_ids(self.env)
        self.assertIn('uuid-original',saved[self.env['MOVIEDIR']])
        (self.uuids/'uuid-original').rename(self.uuids/'uuid-replacement')
        with self.assertRaisesRegex(ValueError,'changed'):
            v.mount_ids(self.env,saved)
        fresh = v.mount_ids(self.env)
        (self.disk/'movies').rmdir()
        with self.assertRaisesRegex(ValueError,'missing'):
            v.mount_ids(self.env,fresh)

    def test_worker_requires_host_mount_table(self):
        self.info.unlink()
        with patch.dict(os.environ, MB_WORKER='1'):
            with self.assertRaisesRegex(ValueError,'mount information'):
                self.prepare()
        self.assertFalse(self.root.exists())

    def test_exchanging_a_folder_for_a_link_cannot_redirect_the_picker(self):
        child = self.disk/'folder'
        child.mkdir()
        inspect = v._existing
        def swap(path):
            result = inspect(path)
            child.rmdir()
            child.symlink_to(self.project)
            return result
        with patch.object(v, '_existing', side_effect=swap):
            with self.assertRaises(OSError):
                v.browse(str(child))

    def test_readonly_or_stale_host_mount(self):
        self.env['MOVIEDIR'] = str(self.disk)
        self.mount(self.disk,'/dev/sdb',flags='ro')
        self.assertTrue(v.mount_ids(self.env))
        self.assertTrue(next(d for d in v.drives() if d['path']==str(self.disk))['readonly'])
        self.choose('radarr')
        with self.assertRaisesRegex(ValueError,'write'):
            self.prepare()
        self.mount(self.disk,'/dev/sdb',dev='999:9')
        with self.assertRaisesRegex(ValueError,'changed'):
            self.prepare()

    def test_pool_requires_live_approved_members(self):
        member = self.home/'disk'
        member.mkdir()
        self.approve(self.disk, member)
        self.env['MOVIEDIR'] = str(self.disk)
        self.mount(self.disk,'media','fuse.mergerfs')
        with self.assertRaisesRegex(ValueError,'Approve'):
            v.mount_ids(self.env)
        self.choose('plex',enabledPaths=['MOVIEDIR'],members={str(self.disk):[str(member)]})
        with self.assertRaisesRegex(ValueError,'member mount'):
            v.mount_ids(self.env)
        self.mount(member,'/dev/sdb')
        saved = v.mount_ids(self.env)
        self.assertIn(str(member),saved)
        self.assertTrue(next(d for d in v.drives() if d['path']==str(self.disk))['pool'])
        with patch.object(os,'getxattr',return_value=b'/mnt/other=RW'):
            with self.assertRaisesRegex(ValueError,'membership'):
                v.mount_ids(self.env,saved)
        self.mount(member,'/dev/sdc')
        with self.assertRaisesRegex(ValueError,'changed'):
            v.mount_ids(self.env,saved)


if __name__ == '__main__':
    unittest.main()
