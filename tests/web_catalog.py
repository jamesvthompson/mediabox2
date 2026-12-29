"""Render each web-worker selection through native Compose, without pulling or starting images."""
import json
import os
from pathlib import Path
import re
from string import Template
import sys
import tempfile

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE/'lib'))


def stock_binds(name, root, env):
    """Default web layouts must keep all existing catalog paths and access modes."""
    spec = (SOURCE/'modules'/f'{name}.yml').read_text()
    block = re.search(r'^    volumes:\n((?:      [^\n]+\n?)+)', spec, re.M)
    result = {}
    for line in block[1].splitlines() if block else []:
        source, target, *mode = Template(line.strip().removeprefix("- '").removesuffix("'")).substitute(env).split(':')
        result[target] = (str(root/source), 'ro' in mode)
    return result


def main(base):
    root = base/'appdata'
    storage = base/'Existing media'
    root.mkdir()
    storage.mkdir()
    os.environ.update(MB_ROOT=str(root), MB_ROOTS=json.dumps([str(storage)]), MB_WORKER='1')
    import settings
    import volumes
    import engine

    assert root == engine.ROOT == volumes.ROOT and settings.SOURCE == SOURCE
    # On the Actions host, our own namespace already sees the host mounts.
    volumes.HOSTINFO = Path('/proc/self/mountinfo')
    volumes.UUIDS = Path('/dev/disk/by-uuid')
    apps = settings.catalog()

    def render(names, paths=None, **options):
        selected = settings.resolve(names, apps)
        env = settings.defaults(root, '127.0.0.1', '127.0.0.0/8')
        for key in ('PIAUNAME','PIAPASS','DUPLICATI_KEY','DUPLICATI_PASS','SQLITE_PASS',
                    'SPEEDTEST_KEY','MINIO_PASS','TDARR_API_KEY','TDARR_ADMIN_PASS'):
            env[key] = 'disposable-ci-value'
        env.update({k:'1'*64 for k in settings.GENERATED | settings.ADMIN_KEYS})
        env.update(GLUETUN_PROVIDER='protonvpn', GLUETUN_BACKEND='protonvpn',
                   GLUETUN_PROTOCOL='openvpn', TS_APPS='jellyfin', TS_SERVE_JSON='{}')
        env.update(paths or {}, MEDIABOX_SERVICES=' '.join(selected), MB_STORAGE=json.dumps(options))
        stack = engine.Stack(env, apps)
        planned = settings.mount_ids(env)
        model = stack.model()
        assert set(model) == set(selected)
        targets = {}
        for name, svc in model.items():
            actual = targets[name] = {}
            for bind in svc.get('volumes', []):
                path = Path(bind['source'])
                target = bind['target']
                assert bind['type'] == 'bind' and target not in actual, (name, target)
                assert (path.is_relative_to(root) or str(path) in planned or
                        str(path) in ('/etc/localtime','/proc','/sys','/var/run/docker.sock')), (name, path)
                actual[target] = (str(path), bool(bind.get('read_only')))
                if str(path) in planned:
                    assert not (bind.get('bind') or {}).get('create_host_path'), (name, path)
                    assert svc.get('restart', 'no') == 'no', name
            if not options:
                assert actual == stock_binds(name, root, env), (name, actual)
        engine.prepare_paths(model, env)
        assert settings.mount_ids(env, planned) == planned
        assert all(Path(path).is_dir() for path in planned)
        return targets

    for name in settings.public(apps):
        paths = {key: str(storage/name/sub) for key,sub in settings.PATHS.items()}
        render([name], paths)
        print('PASS', name, 'worker Compose model and paths', flush=True)

    pair = render(['syncthing','filebrowser-quantum'], optimized=False)
    assert pair['filebrowser-quantum']['/srv/Shared'] == (str(root/'syncthing/Shared'),False)
    assert pair['filebrowser-quantum']['/srv'] == (str(root/'filebrowser-quantum/shared'),False)
    assert (root/'filebrowser-quantum/shared/Shared').is_dir()
    print('PASS shared folder created without exposing Syncthing settings')

    # Render but do not pass through hardware. Selection must be the only source of device grants.
    selected = settings.resolve(['scrutiny'],apps)
    check=settings.defaults(root,'127.0.0.1','127.0.0.0/8')
    check.update(MEDIABOX_SERVICES=' '.join(selected),MB_STORAGE='{}',MB_DISKS='sda',
                 SCRUTINY_DB_PASS='a'*64,SCRUTINY_DB_TOKEN='b'*64)
    collector=engine.Stack(check,apps).model()['scrutiny-collector']
    assert collector['environment']['COLLECTOR_RUN_STARTUP']=='true'
    assert collector['cap_add']==['SYS_RAWIO'] and not collector.get('privileged')
    assert len(collector['devices'])==1
    dev=collector['devices'][0]
    assert (dev=='/dev/sda:/dev/sda:r' if isinstance(dev,str) else
            dev['source']==dev['target']=='/dev/sda' and dev['permissions']=='r')
    assert collector['volumes'][0]['read_only'] and not collector['volumes'][0].get('bind',{}).get('create_host_path')
    print('PASS explicitly selected, read-only hardware monitoring model')

    # Exercise layouts where the browser deliberately changes the default bindings.
    legacy = storage/'content'
    paths = dict(DLDIR=str(legacy), MOVIEDIR=str(legacy/'Movies'), TVDIR=str(legacy/'TVShows'))
    additional = storage/'Movies 2'
    model = render(['jellyfin','sabnzbd','radarr'], paths, enabledPaths=['MOVIEDIR'],
                   extra={'MOVIEDIR':[str(additional)]})
    assert model['jellyfin']['/media/movies-2'] == (str(additional),True)
    assert '/media/tv' not in model['jellyfin'] and not (legacy/'TVShows').exists()
    for target in ('/data','/downloads'):
        assert target not in model['sabnzbd']
        for child in ('completed','incomplete'):
            assert model['sabnzbd'][target+'/'+child] == (str(legacy/child),False)
    model = render(['qbittorrentvpn','sonarr','radarr','lidarr'], optimized=True)
    assert model['qbittorrentvpn']['/data/downloads'] == (str(root/'content/downloads'),False)
    for name in ('sonarr','radarr','lidarr'):
        assert model[name]['/data'] == (str(root/'content'),False)
        assert '/data/completed' not in model[name]
    print(f'PASS {len(settings.public(apps))} individual worker configurations and 3 multi-app storage layouts')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='mediabox-web-') as folder:
        main(Path(folder).resolve())
