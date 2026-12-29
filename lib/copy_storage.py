"""Verified, copy-only transfer in a socketless container with a read-only source."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import sys

from settings import require
import volumes


def inventory(folder):
    entries = {}
    device = folder.stat().st_dev
    def visit(path):
        with os.scandir(path) as rows:
            for row in rows:
                child = Path(row.path)
                info = row.stat(follow_symlinks=False)
                directory = stat.S_ISDIR(info.st_mode)
                require(directory or stat.S_ISREG(info.st_mode),
                        'Copy only ordinary files and directories. Check links and special files.')
                require(info.st_dev == device, 'Copy one filesystem at a time.')
                entries[child.relative_to(folder)] = (info.st_mode, info.st_size, info.st_mtime_ns,
                                                      info.st_dev, info.st_ino, info.st_ctime_ns)
                if directory:
                    visit(child)
    visit(folder)
    return entries


def verify_file(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
        require(stat.S_ISREG(os.fstat(stream.fileno()).st_mode), 'Unexpected file type during verification.')
        return hashlib.file_digest(stream, 'sha256').digest()


def transfer(source, target):
    require(all(p.is_dir() and p.resolve() == p for p in (source, target)), 'Choose existing unlinked folders.')
    require(not source.is_relative_to(target) and not target.is_relative_to(source) and
            not source.samefile(target), 'Choose separate source and destination folders.')
    require(not any(target.iterdir()), 'Choose a completely empty destination.')
    entries = inventory(source)
    require((target.stat().st_dev, target.stat().st_ino) not in {info[3:5] for info in entries.values()},
            'The destination is inside the source.')
    total = sum(info[1] for info in entries.values() if stat.S_ISREG(info[0]))
    require(shutil.disk_usage(target).free > total, 'The destination needs more free space.')
    hashes = {}
    for relative, (mode, size, mtime, *_) in entries.items():
        origin, copy = source/relative, target/relative
        if stat.S_ISDIR(mode):
            copy.mkdir(mode=0o700)
            continue
        digest = hashlib.sha256()
        with os.fdopen(os.open(origin, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as src:
            require(stat.S_ISREG(os.fstat(src.fileno()).st_mode), 'Unexpected file type during copy.')
            with copy.open('xb') as dst:
                while chunk := src.read(1024*1024):
                    digest.update(chunk)
                    dst.write(chunk)
                require(dst.tell() == size, 'A source file changed length.')
                dst.flush()
                os.fsync(dst.fileno())
        hashes[relative] = digest.digest()
    copied = inventory(target)
    require(copied.keys() == entries.keys(), 'The destination file list changed.')
    for relative, digest in hashes.items():
        require(verify_file(source/relative) == digest == verify_file(target/relative),
                'Content verification failed. Keep the original paths.')
    require(inventory(source) == entries, 'The source changed during the copy. Keep the original paths.')
    require(inventory(target) == copied, 'The destination changed during verification. Keep the original paths.')
    for relative, (mode, _, mtime, *_) in reversed(entries.items()):
        path = target/relative
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            info = os.fstat(fd)
            require((info.st_dev, info.st_ino) == copied[relative][3:5], 'The copied file changed.')
            os.utime(fd, ns=(mtime, mtime))
            os.fchmod(fd, mode & 0o777)
        finally:
            os.close(fd)
    print(f'Verified {len(hashes)} files ({total} bytes). Originals and stack paths are unchanged.')


def main(source, target):
    os.umask(0o077)
    os.environ['MB_ROOTS'] = json.dumps([str(source), str(target)])
    mounts = volumes._mounts()
    for path in (source, target):
        existing, _, _ = volumes._inspect(path, mounts, path == target)
        require(existing == path and not any(p != path and p.is_relative_to(path) for p in mounts),
                'Choose one mounted folder without nested filesystems.')
    transfer(source, target)


if __name__ == '__main__':
    try:
        main(Path(sys.argv[1]), Path(sys.argv[2]))
    except (ValueError, OSError) as error:
        sys.exit(f'Copy stopped. Originals kept. Check the destination before retrying. {error}')
