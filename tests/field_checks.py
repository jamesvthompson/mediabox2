"""Report local prerequisites and compare offline copies of selected SQLite records."""
import argparse
from contextlib import ExitStack, closing
from datetime import datetime, timezone
from itertools import zip_longest
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'lib'))
import advanced
import hardware
import network_tools


# Fixed queries only. Never emit paths, labels, account names or database rows.
RECORDS = {
    'RootFolders': ('Id','Path'),
    'Tags': ('Id','Label'),
    'Series': ('Id','Title','Path'),
    'Movies': ('Id','Title','Path'),
    'Users': ('Id','Username'),
    'BaseItems': ('Id','Name'),
    'UserData': ('UserId','ItemId','Played'),
    'UserDatas': ('UserId','ItemId','Played'),
    'metadata_items': ('id','title'),
    'metadata_item_settings': ('account_id','guid','view_count'),
}


def inventory():
    # Device names and persistent identifiers stay local. A VM can also expose
    # block nodes, so this count is never proof of physical drive health.
    disks = sum((Path('/dev')/name).is_block_device() for name in advanced.devices())
    return dict(gpuCandidates=list(hardware.available()), blockDevices=disks,
                tunDevice=Path('/dev/net/tun').is_char_device())


def providers(root):
    root = root.absolute()
    # Check permissions and presence only. Do not read credentials or state.
    private = network_tools._private_file
    return dict(tailscaleStateFile=private(root/'tailscale/tailscaled.state'),
                openvpnFiles=all(private(root/'gluetun'/name) for name in ('openvpn_user','openvpn_password')),
                wireguardFile=private(root/'gluetun/wireguard_private_key'))


def offline(path):
    # Immutable mode creates no journal or shared memory files. It is only
    # appropriate for static backups. Never silently discard unapplied writes.
    if path.resolve(strict=True)!=path.absolute() or not path.is_file() or not path.stat().st_size:
        raise ValueError
    for suffix in ('-wal','-journal','-shm'):
        sidecar = path.with_name(path.name+suffix)
        if sidecar.is_symlink() or (sidecar.exists() and sidecar.stat().st_size):
            raise ValueError
    return path.stat()


def compare(before, after):
    copies = [before, after]
    stats = [offline(path) for path in copies]
    if before.samefile(after):
        raise ValueError
    with ExitStack() as stack:
        databases = []
        tables = []
        for path in copies:
            uri = path.absolute().as_uri()+'?mode=ro&immutable=1'
            db = stack.enter_context(closing(sqlite3.connect(uri,uri=True)))
            db.execute('PRAGMA trusted_schema=OFF')
            db.execute('PRAGMA query_only=ON')
            db.execute('PRAGMA temp_store=MEMORY')
            if db.execute('PRAGMA quick_check(1)').fetchone()!=('ok',):
                raise ValueError
            databases.append(db)
            tables.append({name.lower() for name, in db.execute(
                "SELECT name FROM sqlite_schema WHERE type='table' AND sql LIKE 'CREATE TABLE %'")})
        checked = []
        for name, columns in RECORDS.items():
            present = [name.lower() in names for names in tables]
            if not any(present):
                continue
            if not all(present):
                return dict(status='different',table=name)
            # Plain, fixed identifiers make missing columns an error, never a
            # double-quoted SQLite string literal that matches every record.
            fields = ','.join(columns)
            query = f'SELECT {fields} FROM {name} ORDER BY {fields}'
            left, right = [db.execute(query) for db in databases]
            populated = False
            for original, imported in zip_longest(left,right):
                if original!=imported:
                    return dict(status='different',table=name)
                populated = True
            if populated:
                checked.append(name)
        for path, previous in zip(copies, stats):
            now = offline(path)
            if (now.st_dev,now.st_ino,now.st_size,now.st_mtime_ns) != (
                    previous.st_dev,previous.st_ino,previous.st_size,previous.st_mtime_ns):
                raise ValueError
    return dict(status='matched',tables=checked) if checked else dict(status='no-supported-records')


def report(pairs, root=None):
    result = dict(time=datetime.now(timezone.utc).isoformat(), devices=inventory(),
                  providerFiles='not-checked', databases=[],
                  unverified=['hardware-transcode','physical-drive-SMART','VPN-egress',
                              'private-HTTPS','Plex-Pass','playback','legacy-rollback'])
    if root is not None:
        try:
            if not root.is_dir():
                raise ValueError
            result['providerFiles'] = providers(root)
        except (OSError,ValueError):
            result['providerFiles'] = 'unavailable'
    for before, after in pairs:
        try:
            check = compare(before, after)
        except (OSError,ValueError,sqlite3.Error):
            check = dict(status='unavailable')
        result['databases'].append(check)
    return result


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', action='append', type=Path, nargs=2, default=[],
                        metavar=('BEFORE','AFTER'), help='Two distinct, stopped SQLite backups. Repeat for more apps.')
    parser.add_argument('--providers', type=Path, metavar='APPDATA',
                        help='Check for private Gluetun and Tailscale files without opening them.')
    args = parser.parse_args()
    evidence = report(args.database,args.providers)
    print(json.dumps(evidence,sort_keys=True))
    if evidence['providerFiles']=='unavailable' or any(
            row['status']!='matched' for row in evidence['databases']):
        raise SystemExit(1)
