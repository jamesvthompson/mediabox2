"""Offline, same-host application snapshots. Caller serializes operations and stops the project."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import time

if __package__:
    from .settings import read_env
else:
    from settings import read_env

SOURCE = Path(__file__).resolve().parents[1]
CONTROLS = (".env", ".mounts.json", ".images.json")
FORMAT = 1


def _catalog(ids):
    if isinstance(ids, str):
        ids = ids.split()
    if not isinstance(ids, (list, tuple, set)) or not ids:
        raise ValueError("A non-empty selection is required.")
    for key in ids:
        if (not isinstance(key, str) or not re.fullmatch("[a-z0-9][a-z0-9_-]*", key)
                or not (SOURCE / "modules" / (key + ".yml")).is_file() or key.endswith("-gpu")):
            raise ValueError(f"Unknown application ID {key!r}.")
    return list(dict.fromkeys(ids))


def _expects_directory(key):
    return re.search(r"\./" + re.escape(key) + r"[/:]", (SOURCE / "modules" / (key + ".yml")).read_text())


def _root(root):
    path = Path(root).expanduser().resolve(strict=True)
    if not path.is_dir() or path in (Path("/"), Path.home()):
        raise ValueError("Choose a dedicated installation directory.")
    return path


def _protect(root, names, *, legacy=False):
    # is_mount alone misses same-filesystem bind mounts. Check nested mounts too.
    mountinfo = Path("/proc/self/mountinfo")
    if mountinfo.exists():
        for line in mountinfo.read_text(errors="surrogateescape").splitlines():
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


def _copy(paths, stage, records=None):
    records = records if records is not None else _manifest(paths)
    size = sum(row[4] for row in records.values() if row[0] == "file")
    if shutil.disk_usage(stage).free < size + 1024 * 1024:
        raise ValueError("Insufficient free space for the complete copy.")
    for name, path in paths.items():
        if path.is_dir():
            shutil.copytree(path, stage / name, symlinks=True)
        else:
            shutil.copy2(path, stage / name, follow_symlinks=False)
    copied = _manifest({k: stage / k for k in paths})
    if records != copied:
        raise ValueError("Copy verification failed. Check file ownership, groups and running applications.")
    return copied


def backup(root, services, destination=None):
    """Snapshot selected service directories and private controls. No media or source tree."""
    root = _root(root)
    ids = _catalog(services)
    settings = read_env(root / ".env")
    project = settings.get("COMPOSE_PROJECT_NAME", "")
    if set(settings.get("MEDIABOX_SERVICES", "").split()) != set(ids):
        raise ValueError("Service selection must match the installed settings.")
    if not re.fullmatch("[a-z0-9][a-z0-9_-]*", project):
        raise ValueError("Invalid project name.")
    names = list(CONTROLS) + ids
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
    for key in ids:
        if key not in paths and _expects_directory(key):
            raise ValueError(f"Missing app directory {root / key}. Refusing an incomplete snapshot.")
    with tempfile.TemporaryDirectory(prefix=".partial-", dir=parent) as temp:
        work = Path(temp)
        data = work / "data"
        data.mkdir(mode=0o700)
        records = _copy(paths, data)
        meta = dict(version=FORMAT, services=ids, project=project, records=records)
        (work / "manifest.json").write_text(json.dumps(meta, sort_keys=True) + "\n")
        final = parent / (time.strftime("%Y%m%d-%H%M%S-") + work.name[9:])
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
    ids = _catalog(meta.get("services"))
    paths = {p.name: p for p in data.iterdir()}
    if not set(CONTROLS) <= paths.keys() or set(paths) - set(CONTROLS) - set(ids):
        raise ValueError("Unexpected or missing snapshot entries.")
    if any(p.is_symlink() or not (p.is_dir() if k in ids else p.is_file()) for k, p in paths.items()):
        raise ValueError("Invalid snapshot file types.")
    if any(key not in paths and _expects_directory(key) for key in ids):
        raise ValueError("Missing application directory in backup.")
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


def _install(root, paths, replace, records=None):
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


def inspect_legacy(path):
    proc = subprocess.run(["bash", str(SOURCE / "legacy-migration-prep.sh"), "--json", "--", str(path)],
                          capture_output=True, text=True)
    if proc.returncode:
        raise ValueError(proc.stderr.strip() or "Legacy preflight failed.")
    info = json.loads(proc.stdout)
    info["root"], info["env"] = Path(info["root"]), Path(info["env"])
    if not set(info["services"]).intersection(p.stem for p in (SOURCE / "modules").glob("*.yml")):
        raise ValueError("No recognized Mediabox services.")
    return info


def import_legacy(root, path, services=None):
    """Copy selected legacy application directories. Keep the old project intact."""
    root = _root(root)
    info = inspect_legacy(path)
    origin = info["root"]
    if info["running"] or root.is_relative_to(origin) or origin.is_relative_to(root):
        raise ValueError("Use separate installation directories and stop the old stack before import.")
    selected = _catalog(info["services"] if services is None else services)
    paths = {}
    for name in selected:
        source = name
        if name == "seerr" and name not in info["services"]:
            alternatives = set(info["services"]) & {"overseerr", "jellyseerr"}
            if len(alternatives) > 1:
                raise ValueError("Select and reconcile one request database before migration.")
            if alternatives:
                source = alternatives.pop()
        if source not in info["services"]:
            continue
        folder = origin / source
        if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
            raise ValueError(f"Unexpected legacy path: {folder}")
        if folder.exists():
            paths[name] = folder
        elif _expects_directory(name):
            raise ValueError(f"Missing legacy app directory {folder}. Verify its bind mount before import.")
    _protect(origin, [p.name for p in paths.values()], legacy=True)
    _install(root, paths, False)
    return list(paths)
