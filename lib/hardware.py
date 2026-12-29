"""Optional device passthrough and a synthetic encode in a running media server."""
from pathlib import Path
import re
import subprocess

from settings import require

PLAYERS = ('plex', 'jellyfin')
MODES = ('none', 'intel', 'amd', 'nvidia')
VENDORS = {'0x8086': 'intel', '0x1002': 'amd'}
ENCODERS = {'none': 'libx264', 'intel': 'h264_vaapi', 'amd': 'h264_vaapi', 'nvidia': 'h264_nvenc'}


def devices():
    """Match a DRM render node to its vendor, even with several GPUs installed."""
    result = {}
    for path in sorted(Path('/dev/dri').glob('renderD*')):
        if not re.fullmatch(r'renderD[0-9]+', path.name) or not path.is_char_device():
            continue
        try:
            vendor = (Path('/sys/class/drm') / path.name / 'device/vendor').read_text().strip().lower()
            gid = path.stat().st_gid
        except OSError:
            continue
        if vendor in VENDORS and gid:
            result.setdefault(VENDORS[vendor], (str(path), str(gid)))
    return result


def available():
    found = set(devices())
    if Path('/dev/nvidiactl').is_char_device() and any(
            p.is_char_device() for p in Path('/dev').glob('nvidia[0-9]*')):
        found.add('nvidia')
    return tuple(v for v in MODES if v in found)


def mode(env, app):
    return env.get(app.upper() + '_GPU', 'none') if app in PLAYERS else 'none'


def fragments(env, app):
    suffix = mode(env, app)
    if suffix == 'none':
        return [app]
    return [app, app + ('-nvidia-gpu' if suffix == 'nvidia' else '-vaapi-gpu')]


def variables(env, ids):
    """Computed only for Compose. Offline config previews may lack a device."""
    result = {}
    detected = None
    for app in ids:
        vendor = mode(env, app)
        if vendor in ('intel', 'amd'):
            if detected is None:
                detected = devices()
            path, group = detected.get(vendor, ('/dev/dri/missing-' + vendor, '65534'))
            result[app.upper() + '_RENDER_DEVICE'] = path
            result[app.upper() + '_RENDER_GID'] = group
    return result


def preflight(env, ids, runtimes):
    selected = {mode(env, app) for app in ids} - {'none'}
    if not selected:
        return
    detected = available()
    for vendor in selected:
        hint = ('Check NVIDIA drivers and /dev/nvidiactl.' if vendor == 'nvidia' else
                'Check /dev/dri/renderD* and its non-root render group.')
        require(vendor in detected,
                f'{vendor.upper()} GPU unavailable. {hint} Choose software in settings to continue.')
    if 'nvidia' in selected:
        require('nvidia' in runtimes(), 'Install NVIDIA Container Toolkit and configure Docker or choose software.')


def _encode(cid, app, vendor, path=None):
    # A fixed encoder, stdout and a bounded local input prevent a silent software
    # fallback or a dependency on the user's library. No playback session is created.
    cmd = ['docker', 'exec', '-i']
    if app == 'plex':
        cmd += ['--user', 'plex', cid, '/usr/lib/plexmediaserver/Plex Transcoder']
    else:
        cmd += [cid, '/usr/lib/jellyfin-ffmpeg/ffmpeg']
    cmd += ['-v', 'error']
    if path:
        cmd += ['-vaapi_device', path]
    cmd += ['-f', 'rawvideo', '-pix_fmt', 'yuv420p', '-s', '320x192', '-i', 'pipe:0', '-an']
    if path:
        cmd += ['-vf', 'format=nv12,hwupload']
    encoder = 'mpeg2video' if app=='plex' and vendor=='none' else ENCODERS[vendor]
    cmd += ['-c:v', encoder, '-f', 'mpegts', 'pipe:1']
    pixels = 320 * 192
    clip = b''.join(bytes([40 + 8*i])*pixels + b'\x80'*(pixels//2) for i in range(12))
    try:
        proc = subprocess.run(cmd, input=clip, capture_output=True, timeout=45)
    except subprocess.TimeoutExpired:
        raise ValueError(f'{app} encoder timed out. Check the driver and player logs.') from None
    data = proc.stdout
    if proc.returncode or len(data) < 188*4 or len(data) % 188 or any(b != 0x47 for b in data[::188]):
        detail = proc.stderr.decode(errors='replace').strip().splitlines()[:2]
        raise ValueError(f'{app} {encoder} test failed. ' + ' '.join(detail)[:300] +
                         ' Check the driver, container device access and codec support. See HARDWARE.md.')
    print(f'{app}: {encoder} encoded a silent test clip ({len(data)} bytes).')


def check(stack, requested=None):
    """Test configured Plex/Jellyfin encoders. Explicit none runs the CPU control."""
    require(requested is None or requested in MODES, 'Unknown GPU setting.')
    players = [name for name in stack.ids if name in PLAYERS]
    require(players, 'The encoder check needs a running Plex or Jellyfin server.')
    selected = [app for app in players if requested in (None, 'none', mode(stack.env, app))]
    require(selected, f'No player configured for {requested}. Run mediabox.sh settings --gpu {requested} first.')
    for app in selected:
        vendor = requested or mode(stack.env, app)
        cid = stack.call('ps', '-q', app, capture=True).strip()
        require(re.fullmatch(r'[a-f0-9]{12,64}', cid), f'Start {app} before testing its encoder.')
        path = None
        if vendor != 'none':
            require(vendor in available(), f'No usable {vendor} GPU detected. See HARDWARE.md.')
            if vendor != 'nvidia':
                path = devices()[vendor][0]
            print(f'{app}: checking {vendor}' + (f' via {path}' if path else ' via NVENC'))
        _encode(cid, app, vendor, path)
        if vendor != 'none':
            if app == 'plex':
                print('Verify Plex Pass and enable hardware acceleration under Settings > Transcoder.')
            else:
                print('Select ' + ('VA-API and ' + path if path else 'NVIDIA NVENC') +
                      ' in the Jellyfin playback settings.')
    print('This checks encoding only. Force a lower bitrate on a client to verify playback and decoding.')
