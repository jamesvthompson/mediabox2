"""Private application sharing and VPN enrollment for catalog deployments."""
import base64
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import stat


# Only KEYS are saved to settings. INPUTS are accepted from the installer.
SENSITIVE = {'GLUETUN_USER', 'GLUETUN_PASS', 'TS_AUTHKEY'}
INPUTS = SENSITIVE | {'GLUETUN_PROVIDER', 'TS_APPS'}
KEYS = {'GLUETUN_PROVIDER', 'GLUETUN_BACKEND', 'GLUETUN_PROTOCOL', 'TS_APPS', 'TS_SERVE_JSON'}
PROVIDERS = ('protonvpn', 'nordvpn', 'private internet access', 'proton-wg')
# Docker service name -> (internal HTTP port, private HTTPS port). Keep each
# app at / on a stable, distinct port even if several serve the same HTTP port.
TARGETS = {
    'jellyfin': (8096, 8096), 'plex': (32400, 32400), 'emby': (8096, 8696),
    'seerr': (5055, 5055), 'ombi': (3579, 3579), 'navidrome': (4533, 4533),
    'audiobookshelf': (80, 13378), 'komga': (25600, 25600),
    'immich': (2283, 2283), 'paperless': (8000, 8010), 'syncthing': (8384, 8384),
}


def serve_config(apps):
    """No arbitrary URLs, host paths, public Funnel, routes or admin ports."""
    tcp, web = {}, {}
    for app in apps:
        if app not in TARGETS:
            raise ValueError('Choose a supported app for Tailscale.')
        internal, port = TARGETS[app]
        tcp[str(port)] = {'HTTPS': True}
        web['${TS_CERT_DOMAIN}:' + str(port)] = {
            'Handlers': {'/': {'Proxy': f'http://{app}:{internal}'}}}
    if not tcp:
        raise ValueError('Select at least one app to share through Tailscale.')
    return json.dumps({'TCP': tcp, 'Web': web}, sort_keys=True, separators=(',', ':'))


def _private_file(path):
    """Reject links, shared credentials and unsafe remnants of a failed install."""
    if path.parent.resolve() != path.parent:
        raise ValueError('Use an unlinked application settings folder.')
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or
            info.st_uid != os.geteuid() or info.st_mode & 0o077):
        raise ValueError(f'Check ownership and private permissions on {path.name}.')
    return info.st_size > 0


def _enrolled(root):
    # A daemon that never got past the sign-in screen also creates a state
    # file with a machine key. Do not mistake that for a connected profile.
    state = root/'tailscale/tailscaled.state'
    if not _private_file(state):
        return False
    try:
        data = json.loads(state.read_bytes())
    except (ValueError, UnicodeError):
        raise ValueError('Check Tailscale state or restore a verified backup.') from None
    return isinstance(data, dict) and bool(data.get('_current-profile') and data.get('_profiles'))


def _vpn_files(provider):
    if provider == 'proton-wg':
        return {'wireguard_private_key': 'GLUETUN_PASS'}
    return {'openvpn_user': 'GLUETUN_USER', 'openvpn_password': 'GLUETUN_PASS'}


def _has_vpn(root, provider):
    directory = root/'gluetun'
    marker = directory/'.provider'
    return (provider in PROVIDERS and _private_file(marker) and marker.read_text() == provider
            and all(_private_file(directory/name) for name in _vpn_files(provider)))


def required(name, env, root):
    """Which additional fields to request without returning saved credentials."""
    root = Path(root)
    try:
        if name == 'gluetun':
            provider = env.get('GLUETUN_PROVIDER')
            if not _has_vpn(root, provider):
                return {'GLUETUN_PROVIDER', *_vpn_files(provider).values()}
        if name == 'tailscale':
            return {'TS_APPS'} if _enrolled(root) else {'TS_APPS', 'TS_AUTHKEY'}
    except (ValueError, OSError):
        # A broken optional service must not prevent opening the manager to
        # remove it or restore a backup. Recheck its state when selected.
        return set()
    return set()


def configure(env, ids, root):
    """Validate and derive settings in a review plan. Do not write during preview."""
    root = Path(root)
    if 'gluetun' in ids:
        provider = env.get('GLUETUN_PROVIDER')
        if provider not in PROVIDERS:
            raise ValueError('Choose a VPN provider for Gluetun.')
        wireguard = provider == 'proton-wg'
        env.update(GLUETUN_BACKEND='protonvpn' if wireguard else provider,
                   GLUETUN_PROTOCOL='wireguard' if wireguard else 'openvpn')
        if wireguard:
            env.pop('GLUETUN_USER', None)
        fields = _vpn_files(provider).values()
        if not _has_vpn(root, provider) or any(env.get(k) for k in fields):
            if wireguard:
                key = env.get('GLUETUN_PASS', '')
                if (not re.fullmatch(r'[A-Za-z0-9+/]{43}=', key)
                        or base64.b64encode(base64.b64decode(key)).decode() != key):
                    raise ValueError('Enter the 32-byte base64 PrivateKey from your Proton WireGuard configuration.')
            elif not all(env.get(k) and env[k].isprintable() and env[k] == env[k].strip() for k in fields):
                raise ValueError('Enter the OpenVPN service username and password from your VPN provider.')
    else:
        for key in (INPUTS | KEYS):
            if key.startswith('GLUETUN_'):
                env.pop(key, None)

    if 'tailscale' in ids:
        apps = [app.strip() for app in env.get('TS_APPS', '').split(',')]
        if len(apps) != len(set(apps)) or not set(apps) <= set(ids):
            raise ValueError('Choose one or more installed apps to share through Tailscale.')
        env['TS_SERVE_JSON'] = serve_config(apps)
        env['TS_APPS'] = ','.join(sorted(apps))
        key = env.get('TS_AUTHKEY', '')
        if not _enrolled(root) or key:
            if not re.fullmatch(r'tskey-auth-[A-Za-z0-9_-]{12,256}', key):
                raise ValueError('Enter a one-time Tailscale auth key beginning with tskey-auth-.')
    else:
        for key in ('TS_APPS', 'TS_SERVE_JSON', 'TS_AUTHKEY'):
            env.pop(key, None)


def _directory(root, name):
    directory = root/name
    if (directory.resolve() != directory or not directory.is_dir()
            or directory.stat().st_uid != os.geteuid()):
        raise ValueError(f'Prepare the private {name} settings directory first.')
    directory.chmod(0o700)
    return directory


@contextmanager
def enrollment(env, root):
    """Stage credentials only after preparing mounts and snapshotting the old stack."""
    if __package__:
        from .settings import atomic
    else:
        from settings import atomic
    root = Path(root)
    ids = env['MEDIABOX_SERVICES'].split()
    configure(env, ids, root)
    credentials = {k: env.pop(k) for k in SENSITIVE if k in env}
    staged = None
    previous = {}
    try:
        if 'gluetun' in ids:
            directory = _directory(root, 'gluetun')
            if credentials.get('GLUETUN_PASS'):
                provider = env['GLUETUN_PROVIDER']
                files = _vpn_files(provider)
                # Stale protocol secrets must not accompany new credentials.
                for name in ('openvpn_user', 'openvpn_password', 'wireguard_private_key', '.provider'):
                    path = directory/name
                    previous[path] = path.read_text() if _private_file(path) else None
                    if name in files:
                        atomic(path, credentials[files[name]])
                    elif name == '.provider':
                        atomic(path, provider)
                    else:
                        path.unlink(missing_ok=True)
        if 'tailscale' in ids:
            path = _directory(root, 'tailscale')/'.mb-enroll'
            _private_file(path)
            staged = path
            staged.unlink(missing_ok=True)
            if credentials.get('TS_AUTHKEY'):
                atomic(staged, credentials['TS_AUTHKEY'])
        yield
    except BaseException:
        for path, value in previous.items():
            if value is None:
                path.unlink(missing_ok=True)
            else:
                atomic(path, value)
        raise
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)
