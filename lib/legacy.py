"""Read the original tom472/mediabox layout as data, never as shell or Compose input."""
import hashlib
from pathlib import Path
import re
import subprocess

if __package__:
    from .settings import PATHS, read_env, require
else:
    from settings import PATHS, read_env, require


# The upstream project used ./<service> for its configuration. Keep these
# mappings independent of which templates are advertised for new installs.
# SABnzbd was also documented for installations using ./sabnzbd.
# Source layout at tom472/mediabox 4b411469fd6719c653761c03d60eb11facb222bc.
TARGETS = frozenset("""
    bazarr couchpotato delugevpn dozzle duplicati emby filebrowser flaresolverr
    glances headphones jackett jellyfin lidarr maintainerr metube netdata
    nzbget nzbhydra2 ombi seerr plex portainer prowlarr radarr requestrr sickchill
    sabnzbd sonarr speedtest sqlitebrowser tdarr tdarr-node tautulli tubesync watchtower
""".split())
ALIASES = {"overseerr": "seerr", "jellyseerr": "seerr"}
# Show these in the import review but never read or copy their folders. The
# launcher replaces both dashboards. MinIO requires a separate object export.
MANUAL_ONLY = frozenset({"homer", "dashy", "minio"})
# tdarr-node shares ./tdarr.
NO_FOLDER = frozenset({"dozzle", "netdata", "tdarr-node", "watchtower"})


def _services(text):
    """Only parse the simple service headings emitted by the original installer."""
    blocks = re.findall(r"^services:[ \t]*(?:#.*)?\n((?:(?:[ \t#].*)?\n)*)", text + "\n", re.M)
    require(len(blocks) == 1, "Cannot identify one legacy services section.")
    ids = []
    width = None
    for line in blocks[0].splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if width is None:
            width = indent
        if indent > width:
            continue
        heading = re.fullmatch(r"([a-zA-Z0-9][a-zA-Z0-9_.-]*):\s*(?:#.*)?", line[indent:])
        require(width and indent == width and heading, "Cannot identify a legacy service heading.")
        # The service was arch-delugevpn, but its directory is ./delugevpn.
        ids.append("delugevpn" if heading[1] == "arch-delugevpn" else heading[1])
    require(ids and len(set(ids)) == len(ids), "Cannot identify unique legacy services.")
    return ids


def _running(project, root):
    fmt = '{{.Label "com.docker.compose.project"}}\t{{.Label "com.docker.compose.project.working_dir"}}'
    try:
        rows = subprocess.run(["docker", "ps", "--format", fmt], check=True, text=True,
                              capture_output=True, timeout=30).stdout.splitlines()
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("Cannot verify that the old stack is stopped. Check Docker access.") from exc
    for row in rows:
        label, _, directory = row.partition("\t")
        if label == project or directory == str(root):
            return True
    return False


def inspect_legacy(path):
    root = Path(path).expanduser().resolve(strict=True)
    require(root not in (Path("/"), Path.home()) and not (root / "compose.base.yml").exists(),
            "Choose the original Mediabox installation directory.")
    env = root / ".env"
    choices = [root / name for name in ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml")
               if (root / name).exists()]
    require(len(choices) == 1 and all(p.is_file() and not p.is_symlink()
            and p.stat().st_size <= 2 * 1024 * 1024 for p in [env, *choices]),
            "Expected a regular .env file and exactly one local Compose file up to 2 MiB.")
    pairs = read_env(env, legacy=True)
    require(all(pairs.get(k) for k in ("DLDIR", "TVDIR", "MOVIEDIR")),
            "Missing legacy downloads, TV or movie path.")
    state = root / ".mediabox_state"
    require(not state.is_symlink() and (state.is_file() or {"PMSTAG", "CIDR_ADDRESS"} <= pairs.keys()),
            "Missing Mediabox installation markers.")
    text = choices[0].read_text()
    services = _services(text)
    targets, manual = [], []
    for name in services:
        target = ALIASES.get(name, name)
        if target in TARGETS:
            if target not in targets:
                targets.append(target)
        else:
            manual.append(name)
    require(targets or MANUAL_ONLY.intersection(manual), "No recognized Mediabox services.")
    explicit = re.search(r"^name:\s*([a-z0-9_-]+)\s*$", text, re.M)
    project = pairs.get("COMPOSE_PROJECT_NAME") or (explicit[1] if explicit else root.name.lower())
    require(re.fullmatch("[a-z0-9][a-z0-9_-]*", project),
            "Cannot determine the old project name. Confirm COMPOSE_PROJECT_NAME first.")
    # Private, worker-only change detector. Never expose .env or its digest to clients.
    fingerprint = hashlib.sha256(env.read_bytes() + b"\x00" + text.encode()).hexdigest()
    return dict(root=root, env=env, services=services, targets=targets, manual=manual, project=project,
                running=_running(project, root), fingerprint=fingerprint)


def selection(info, selected=None):
    if selected is None:
        unknown = sorted(set(info["manual"]) - MANUAL_ONLY)
        require(not unknown, "Select which apps to import. Unmapped services: " + ", ".join(unknown))
        selected = info["targets"]
    require(isinstance(selected, list) and selected and
            all(isinstance(s, str) and s in info["targets"] for s in selected)
            and len(set(selected)) == len(selected), "Choose at least one recognized legacy application.")
    if "seerr" in selected:
        sources = [name for name in info["services"] if ALIASES.get(name, name) == "seerr"]
        require(len(sources) == 1, "Select and reconcile one request database before migration.")
    return selected


def folders(info, selected):
    """Map target IDs to old directory names, without touching unrelated apps or media."""
    selected = selection(info, selected)
    return {ALIASES.get(s, s): s for s in info["services"]
            if ALIASES.get(s, s) in selected and s not in NO_FOLDER}


def legacy_env(info, env, apps, selected=None):
    require(not info["running"], "Stop the old project before importing.")
    ids = selection(info, selected)
    missing = set(ids) - set(apps)
    require(not missing, "Missing import templates: " + ", ".join(sorted(missing)))
    data = read_env(info["env"], legacy=True)
    for key in PATHS:
        if data.get(key):
            # Carry forward even an offline library. The catalog checks only
            # the mounts consumed by the selected apps before deployment.
            env[key] = str((info["root"] / data[key]).resolve())
    settings = {"plex": ("PMSTAG", "PLEX_GPU"), "delugevpn": ("PIAUNAME", "PIAPASS"),
                "duplicati": ("DUPLICATI_KEY", "DUPLICATI_PASS"), "speedtest": ("SPEEDTEST_KEY",),
                "sqlitebrowser": ("SQLITE_PASS",), "tdarr-node": ("TDARR_API_KEY", "TDARR_ADMIN_PASS")}
    keys = {"TZ"}.union(*(settings.get(name, ()) for name in ids))
    env.update({key: data[key] for key in keys if data.get(key)})
    if env.get("PMSTAG") == "plexpass":
        env["PMSTAG"] = "beta"
    return ids
