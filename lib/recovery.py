"""Offline, same-host application snapshots. Caller serializes operations and stops the project."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
import time

if __package__:
    from .legacy import folders, inspect_legacy
    from .settings import atomic, read_env
else:
    from legacy import folders, inspect_legacy
    from settings import atomic, read_env

SOURCE = Path(__file__).resolve().parents[1]
CONTROLS = (".env", ".mounts.json", ".images.json")
FORMAT = 2
# Version 2 records the directories owned by each catalog project. Every
# service has its own directory except stateless apps and the shared Tdarr node.
NO_DIRECTORY = frozenset({"byparr", "dozzle", "netdata", "tdarr-node", "watchtower", "scrutiny-collector",
                          "paperless-office", "gotenberg"})
RESERVED = frozenset({"content", "backups", "projects"})
RESERVE = 64 * 1024 * 1024
AUTO_NAME = re.compile(r"auto-[0-9]{8}-[0-9]{6}-[a-z0-9_]{8}")


def _catalog(ids, *, restoring=False):
    if isinstance(ids, str):
        ids = ids.split()
    if not isinstance(ids, (list, tuple, set)) or not ids:
        raise ValueError("A non-empty selection is required.")
    for key in ids:
        if (not isinstance(key, str) or not re.fullmatch("[a-z0-9][a-z0-9_-]*", key)
                or key in RESERVED or key.endswith("-gpu")
                or (not restoring and not (SOURCE / "modules" / (key + ".yml")).is_file())):
            raise ValueError(f"Unknown application ID {key!r}.")
    return list(dict.fromkeys(ids))


def _directories(ids):
    return [key for key in ids if key not in NO_DIRECTORY]


def _root(root):
    path = Path(root).expanduser().resolve(strict=True)
    if not path.is_dir() or path in (Path("/"), Path.home()):
        raise ValueError("Choose a dedicated installation directory.")
    return path


def _protect(root, names, *, legacy=False):
    # is_mount alone misses same-filesystem bind mounts. Check nested mounts too.
    mountinfo = Path("/proc/self/mountinfo")
    try:
        rows = mountinfo.read_text(errors="surrogateescape").splitlines()
    except FileNotFoundError:
        if sys.platform.startswith("linux"):
            raise ValueError("Cannot inspect nested mounts in application data.") from None
        rows = []
    for line in rows:
        target = Path(re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), line.split()[4]))
        if target.is_relative_to(root) and any(target.is_relative_to(root / name) for name in names):
            raise ValueError(f"Refusing nested mount in application data: {target}")

    env = root / ".env"
    if env.exists() or env.is_symlink():
        for key, value in read_env(env, legacy=legacy).items():
            if key.endswith("DIR") and value:
                media = (root / value).resolve()
                for name in names:
                    if media.is_relative_to(root / name) or (root / name).is_relative_to(media):
                        raise ValueError(f"Media location {key} overlaps application data in {name}.")
    for name in names:
        path = root / name
        if path.is_symlink() or path.is_mount():
            raise ValueError(f"Refusing linked or mounted application root {path}.")


def _hash(path):
    h = hashlib.sha256()
    with path.open("rb") as data:
        for chunk in iter(lambda: data.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _manifest(paths):
    """No traversal through links or nested mounts. Verify ownership as well as bytes."""
    records = {}
    def visit(path, name, top):
        st = path.lstat()
        if st.st_uid != os.getuid() or st.st_gid != os.getgid():
            raise ValueError(f"Cannot preserve owner {st.st_uid}:{st.st_gid} on {path}. "
                             "See RECOVERY.md before continuing.")
        if stat.S_ISLNK(st.st_mode):
            link = os.readlink(path)
            if path == top or os.path.isabs(link) or not path.resolve().is_relative_to(top):
                raise ValueError(f"External or absolute link in app data: {path}")
            records[name] = ["link", link]
        elif stat.S_ISDIR(st.st_mode):
            records[name] = ["dir", st.st_uid, st.st_gid, stat.S_IMODE(st.st_mode)]
            for p in path.iterdir():
                visit(p, f"{name}/{p.name}", top)
        elif stat.S_ISREG(st.st_mode):
            records[name] = ["file", st.st_uid, st.st_gid, stat.S_IMODE(st.st_mode), st.st_size, _hash(path)]
        else:
            raise ValueError(f"Unsupported special file in application data: {path}")
    for key, path in paths.items():
        visit(path, key, path)
    return records


def _size(amount):
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if amount < 1024 or unit == "TiB":
            return f"{amount:,.1f} {unit}"
        amount /= 1024


def _space(destination, size, count):
    # Copying sparse files may allocate the full logical size. Allow for
    # partial blocks, directories, the manifest and some free working space.
    usage = os.statvfs(destination)
    required = size + (count + 3) * max(4096, usage.f_frsize) + RESERVE
    free = shutil.disk_usage(destination).free
    if free < required:
        raise ValueError(f"Insufficient free space at {destination}. Need about {_size(required)} "
                         f"including reserve, have {_size(free)}. Preserve a verified backup before freeing space.")
    if usage.f_files and usage.f_favail < count + 3:
        raise ValueError(f"Insufficient free file entries at {destination}. Check df -i.")
    return required, free


def check_space(root, services):
    """Fast pre-stop forecast using metadata only. Recheck the actual inventory offline."""
    root = _root(root)
    names = list(CONTROLS) + _directories(_catalog(services))
    _protect(root, names)
    parent = root / "backups"
    if parent.is_symlink() or (parent.exists() and not parent.is_dir()):
        raise ValueError("Check the local backups directory.")
    size = count = 0

    def visit(path):
        nonlocal size, count
        try:
            info = path.lstat()
            count += 1
            if stat.S_ISDIR(info.st_mode):
                for child in path.iterdir():
                    visit(child)
            elif stat.S_ISREG(info.st_mode):
                size += info.st_size
        except FileNotFoundError:
            pass  # Running apps can rotate logs and caches while the estimate runs.

    for name in names:
        visit(root / name)
    return _space(parent if parent.exists() else root, size, count)


def _copy(paths, stage, records=None):
    records = records if records is not None else _manifest(paths)
    size = sum(row[4] for row in records.values() if row[0] == "file")
    _space(stage, size, len(records))
    for name, path in paths.items():
        if path.is_dir():
            shutil.copytree(path, stage / name, symlinks=True)
        else:
            shutil.copy2(path, stage / name, follow_symlinks=False)
    copied = _manifest({k: stage / k for k in paths})
    if records != copied:
        raise ValueError("Copy verification failed. Check file ownership, groups and running applications.")
    return copied


def backup(root, services, destination=None, *, automatic=False):
    """Snapshot selected service directories and private controls. No media or source tree."""
    root = _root(root)
    ids = _catalog(services)
    settings = read_env(root / ".env")
    project = settings.get("COMPOSE_PROJECT_NAME", "")
    if set(settings.get("MEDIABOX_SERVICES", "").split()) != set(ids):
        raise ValueError("Service selection must match the installed settings.")
    if not re.fullmatch("[a-z0-9][a-z0-9_-]*", project):
        raise ValueError("Invalid project name.")
    directories = _directories(ids)
    names = list(CONTROLS) + directories
    _protect(root, names)
    target = Path(destination or root / "backups").expanduser()
    if target.is_symlink():
        raise ValueError("Choose an unlinked backup directory.")
    parent = target.resolve()
    if parent == root or any(parent.is_relative_to(root / name) for name in names):
        raise ValueError("Choose a separate backup directory.")
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    paths = {k: root / k for k in names if (root / k).exists()}
    if not set(CONTROLS) <= paths.keys():
        raise ValueError("Missing application settings, mount record or saved image lock.")
    if any(not (p.is_dir() if k in ids else p.is_file()) for k, p in paths.items()):
        raise ValueError("Expected regular control files and application directories.")
    for key in directories:
        if key not in paths:
            raise ValueError(f"Missing app directory {root / key}. Refusing an incomplete snapshot.")
    with tempfile.TemporaryDirectory(prefix=".partial-", dir=parent) as temp:
        work = Path(temp)
        data = work / "data"
        data.mkdir(mode=0o700)
        records = _copy(paths, data)
        meta = dict(version=FORMAT, services=ids, directories=directories, project=project, records=records)
        prefix = ""
        if automatic and destination is None:
            meta["kind"] = "automatic"
            prefix = "auto-"
        atomic(work / "manifest.json", json.dumps(meta, sort_keys=True) + "\n")
        final = parent / (prefix + time.strftime("%Y%m%d-%H%M%S-") + work.name[9:])
        work.rename(final)
    return final


def _load(snapshot):
    snapshot = _root(snapshot)
    path = snapshot / "manifest.json"
    data = snapshot / "data"
    if path.is_symlink() or not path.is_file() or data.is_symlink() or not data.is_dir():
        raise ValueError("Missing or linked snapshot manifest or data.")
    meta = json.loads(path.read_text())
    if not isinstance(meta, dict) or meta.get("version") != FORMAT:
        raise ValueError("Unsupported snapshot format.")
    ids = _catalog(meta.get("services"), restoring=True)
    directories = _directories(ids)
    if ids != meta["services"] or directories != meta.get("directories"):
        raise ValueError("Invalid application directory inventory.")
    paths = {p.name: p for p in data.iterdir()}
    if set(paths) != set(CONTROLS).union(directories):
        raise ValueError("Unexpected or missing snapshot entries.")
    if any(p.is_symlink() or not (p.is_dir() if k in ids else p.is_file()) for k, p in paths.items()):
        raise ValueError("Invalid snapshot file types.")
    project = meta.get("project")
    settings = read_env(paths[".env"])
    if (set(settings.get("MEDIABOX_SERVICES", "").split()) != set(ids)
            or not isinstance(project, str) or not re.fullmatch("[a-z0-9][a-z0-9_-]*", project)
            or settings.get("COMPOSE_PROJECT_NAME") != project):
        raise ValueError("Invalid project identity in snapshot.")
    _protect(data, paths)
    return meta, paths


def snapshot_meta(snapshot):
    meta, paths = _load(snapshot)
    if _manifest(paths) != meta.get("records"):
        raise ValueError("Snapshot verification failed.")
    return {"services": meta["services"], "project": meta["project"]}


def keep_count(env):
    value = env.get("BACKUP_KEEP", "0")
    if not re.fullmatch(r"0|[1-9][0-9]?|100", str(value)):
        raise ValueError("Keep 1 to 100 automatic backups, or choose 0 to keep all.")
    return int(value)


def _history(root, project):
    """Only an explicit, local list of successful changes can nominate backups for removal."""
    if not re.fullmatch("[a-z0-9][a-z0-9_-]*", project):
        raise ValueError("Invalid backup project.")
    parent = root / "backups"
    _protect(root, ["backups"])
    if parent.exists() and (parent.stat().st_uid != os.getuid() or parent.stat().st_mode & 0o077):
        raise ValueError("Automatic cleanup requires a private, user-owned backups directory.")
    index = parent / f".history-{project}.json"
    if index.is_symlink():
        raise ValueError("Linked backup history.")
    if not index.exists():
        return index, []
    st = index.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077 or st.st_nlink != 1:
        raise ValueError("Unexpected backup history permissions.")
    data = json.loads(index.read_text())
    if (not isinstance(data, dict) or set(data) != {"version", "project", "root", "items"}
            or data["version"] != 1 or data["root"] != str(root) or data["project"] != project
            or not isinstance(data["items"], list)):
        raise ValueError("Unknown backup history format or installation.")
    seen = set()
    for name, inode, digest in data["items"]:
        if (not AUTO_NAME.fullmatch(name) or name in seen
                or type(inode) is not int or not re.fullmatch("[0-9a-f]{64}", digest)):
            raise ValueError("Unexpected automatic backup history entry.")
        seen.add(name)
    return index, data["items"]


def _verified(parent, item, project, sizes=None):
    """Reject replaced, damaged, unrecognized or manually annotated backups."""
    name, inode, digest = item
    folder = parent / name
    manifest = folder / "manifest.json"
    try:
        st = folder.lstat()
        if (not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_ino != inode
                or st.st_mode & 0o077 or {p.name for p in folder.iterdir()} != {"manifest.json", "data"}
                or not stat.S_ISREG(manifest.lstat().st_mode) or _hash(manifest) != digest):
            return False
        meta, paths = _load(folder)
        if (meta.get("kind") != "automatic" or meta["project"] != project
                or _manifest(paths) != meta.get("records")):
            return False
        if sizes is not None:
            sizes[name] = sum(row[4] for row in meta["records"].values() if row[0] == "file")
        return True
    except (ValueError, OSError, TypeError, KeyError, RuntimeError):
        return False


def report(root, services):
    """Print a read-only estimate of the next backup and automatic rotation."""
    root = _root(root)
    env = read_env(root / ".env")
    project = env["COMPOSE_PROJECT_NAME"]
    keep = keep_count(env)
    print("Backup preview only. No changes will be made.")
    required, free = check_space(root, services)
    print(f"Free {_size(free)}. Estimated requirement {_size(required)} including a 64 MiB reserve.")
    if not keep:
        print("Keep all backups. Automatic cleanup is off.")
        return
    index, items = _history(root, project)
    sizes = {}
    verified = [item for item in items if _verified(index.parent, item, project, sizes)]
    print(f"Keep the newest {keep} automatic backups. Found {len(verified)} verified and managed.")
    print("Managed backup data:", _size(sum(sizes.values())), "before filesystem overhead.")
    if len(verified) != len(items):
        print("Some recorded copies are missing or changed. Those copies are protected.")
    expired = verified[:max(0, len(verified) + 1 - keep)]
    print("After the next successful change, eligible for removal:",
          ", ".join(item[0] for item in expired) or "none")
    if expired:
        print("Data eligible for removal:", _size(sum(sizes[row[0]] for row in expired)))


def maintain(root, snapshot):
    """Register only a completed deployment's rollback copy. Never fail the deployment."""
    try:
        root = _root(root)
        env = read_env(root / ".env")
        keep = keep_count(env)
        if not keep:
            return
        project = env["COMPOSE_PROJECT_NAME"]
        index, items = _history(root, project)
        folder = Path(snapshot)
        if (folder.parent != index.parent or folder.is_symlink() or not AUTO_NAME.fullmatch(folder.name)
                or any(row[0] == folder.name for row in items)):
            raise ValueError("Expected a new local automatic snapshot.")
        manifest = folder / "manifest.json"
        if not stat.S_ISREG(manifest.lstat().st_mode):
            raise ValueError("Missing automatic backup manifest.")
        latest = [folder.name, folder.stat().st_ino, _hash(manifest)]
        # Keep the deployment order even if system time moves backward.
        items.append(latest)
        if len(items) > keep:
            items = [row for row in items if _verified(index.parent, row, project)]
            if not items or items[-1] != latest:
                raise ValueError("The new rollback copy could not be verified.")
        expired = items[:-keep]
        data = dict(version=1, root=str(root), project=project, items=items[-keep:])
        # Forget each candidate before removing it. If interrupted, unlisted copies
        # stay protected, including any incomplete cleanups.
        atomic(index, json.dumps(data) + "\n")
        for row in expired:
            _protect(root, ["backups"])
            if _verified(index.parent, row, project):
                shutil.rmtree(index.parent / row[0])
                print("Removed expired automatic snapshot:", row[0])
    except Exception as exc:
        print("Deployment completed. Backup cleanup stopped.", exc, file=sys.stderr)


def _install(root, paths, replace, records=None, *, before_install=None):
    _protect(root, paths)
    with tempfile.TemporaryDirectory(prefix=".restore-" if replace else ".import-", dir=root) as temp:
        stage = Path(temp)
        _copy(paths, stage, records)
        if "homer" in paths:
            for name in ("env.txt", "mediaboxconfig.html", "ports.txt", "portmap.html"):
                (stage / "homer" / name).unlink(missing_ok=True)
        for name in CONTROLS:
            if name in paths:
                (stage / name).chmod(0o600)

        if before_install is not None:
            before_install()

        # Leave previous data private for manual recovery. Do not delete it after a restore.
        old = Path(tempfile.mkdtemp(prefix=".recovery-", dir=root)) if replace else None
        moved, installed = [], []
        try:
            for name in paths:
                target = root / name
                if target.exists() or target.is_symlink():
                    if not replace or target.is_symlink():
                        raise ValueError(f"Refusing to overwrite existing {target}.")
                    target.rename(old / name)
                    moved.append(name)
                (stage / name).rename(target)
                installed.append(name)
        except BaseException:
            for name in reversed(installed):
                (root / name).rename(stage / name)
            for name in reversed(moved):
                (old / name).rename(root / name)
            raise
        finally:
            if old and not moved:
                old.rmdir()


def restore(root, snapshot):
    root = _root(root)
    meta, paths = _load(snapshot)
    if (root / ".env").exists() and read_env(root / ".env").get("COMPOSE_PROJECT_NAME") != meta["project"]:
        raise ValueError("Snapshot belongs to another project.")
    if any(Path(snapshot).resolve().is_relative_to(root / key) for key in paths):
        raise ValueError("Snapshot is inside a destination directory.")
    if not isinstance(meta.get("records"), dict):
        raise ValueError("Missing snapshot file inventory.")
    _install(root, paths, True, meta["records"])
    return meta["services"]


def import_legacy(root, path, services=None, *, expected_revision=None, before_install=None):
    """Copy selected legacy application directories. Keep the old project intact."""
    root = _root(root)
    info = inspect_legacy(path)
    origin = info["root"]
    if info["running"] or root.is_relative_to(origin) or origin.is_relative_to(root):
        raise ValueError("Use separate installation directories and stop the old stack before import.")
    if expected_revision is not None and info["fingerprint"] != expected_revision:
        raise ValueError("Legacy project changed since the preview. Review it again.")
    paths = {}
    for name, source in folders(info, services).items():
        folder = origin / source
        if folder.is_symlink() or not folder.is_dir():
            raise ValueError(f"Missing or linked legacy app directory {folder}. Verify its bind mount before import.")
        paths[name] = folder
    _protect(origin, [p.name for p in paths.values()], legacy=True)

    def recheck():
        # An operator may restart or edit the original during a long offline copy.
        # Abort while the verified copy is still private and safe to discard.
        current = inspect_legacy(path)
        if (current["running"] or current["root"] != origin
                or current["fingerprint"] != info["fingerprint"]):
            raise ValueError("Legacy project changed during import. Stop the old stack and review it again.")
        if before_install is not None:
            before_install()

    _install(root, paths, False, before_install=recheck)
    return list(paths)
