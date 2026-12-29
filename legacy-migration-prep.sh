#!/usr/bin/env bash
# Standalone read-only legacy check. Safe to download without the rest of the tree.
set -eu
exec python3 -I - "$@" <<'PY'
import argparse
import json
import os
from pathlib import Path
import re
import subprocess

parser = argparse.ArgumentParser(description="Inspect a legacy Mediabox directory without changing anything.")
parser.add_argument("directory", nargs="?", default="~/mediabox")
parser.add_argument("--check-only", action="store_true", help="read-only check (always enabled)")
parser.add_argument("--json", action="store_true", help="machine-readable output")
args = parser.parse_args()

try:
    root = Path(args.directory).expanduser().resolve(strict=True)
    if root in (Path("/"), Path.home()) or (root / "compose.base.yml").exists():
        raise ValueError("Choose the old installation directory.")
    env = root / ".env"
    choices = [root / name for name in ("docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml")
               if (root / name).exists()]
    if len(choices) != 1 or any(p.is_symlink() or not p.is_file() for p in [env, *choices]):
        raise ValueError("Expected a regular .env file and exactly one local Compose file.")
    pairs = {}
    for line in env.read_text().splitlines():
        key, sep, value = line.partition("=")
        if sep and key in {"COMPOSE_PROJECT_NAME", "DLDIR", "TVDIR", "MOVIEDIR", "PMSTAG", "CIDR_ADDRESS"}:
            if key in pairs:
                raise ValueError("Duplicate setting in legacy .env.")
            pairs[key] = value.strip().strip("'\"")
    if not all(pairs.get(key) for key in ("DLDIR", "TVDIR", "MOVIEDIR")):
        raise ValueError("Missing legacy downloads, TV or movie path.")
    state = root / ".mediabox_state"
    if state.is_symlink() or not (state.is_file() or {"PMSTAG", "CIDR_ADDRESS"} <= pairs.keys()):
        raise ValueError("Missing Mediabox installation markers.")
    # Read only the simple service headings emitted by legacy Mediabox.
    # Never pass the legacy project to Compose or evaluate its shell state.
    text = choices[0].read_text()
    block = re.search(r"(?m)^services:[ \t]*(?:#.*)?\n((?:[ \t#].*\n|\n)*)", text + "\n")
    if not block:
        raise ValueError("Cannot identify a legacy services section.")
    headings = re.findall(r"(?m)^( +)([a-z0-9_-]+):", block[1])
    width = min((len(indent) for indent, _ in headings), default=0)
    ids = ["delugevpn" if key == "arch-delugevpn" else key for indent, key in headings if len(indent) == width]
    if not ids or len(set(ids)) != len(ids):
        raise ValueError("Cannot identify unique legacy services.")
    explicit = re.search(r"(?m)^name:\s*([a-z0-9_-]+)\s*$", text)
    project = pairs.get("COMPOSE_PROJECT_NAME") or (explicit[1] if explicit else root.name.lower())
    if not re.fullmatch("[a-z0-9][a-z0-9_-]*", project):
        raise ValueError("Cannot determine the project name. Confirm COMPOSE_PROJECT_NAME first.")
    fmt = '{{.Label "com.docker.compose.project"}}\t{{.Label "com.docker.compose.project.working_dir"}}'
    rows = subprocess.run(["docker", "ps", "--format", fmt], check=True, text=True,
                          capture_output=True, timeout=30).stdout.splitlines()
    active = False
    for row in rows:
        label, _, directory = row.partition("\t")
        if label == project or directory == str(root):
            active = True
    data = dict(root=str(root), env=str(env), services=ids, project=project, running=active)
    if args.json:
        print(json.dumps(data))
    else:
        print("Legacy project", project, "at", root)
        print("Detected services", ", ".join(ids))
        print("Stop the old project before import." if active else "No running project containers detected.")
        print("Read-only check complete. Nothing was stopped, copied or renamed.")
except (ValueError, OSError, subprocess.SubprocessError) as error:
    parser.exit(1, f"Preflight failed. Check Docker access and the installation path. {error}\n")
PY
