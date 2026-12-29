"""Validate one PIA OpenVPN profile. Populate only an empty, approved location."""

import argparse
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

URL = "https://www.privateinternetaccess.com/openvpn/openvpn-strong.zip"
MAX_SIZE = 256 * 1024
ARCHIVE_LIMIT = 8 * 1024 * 1024
# PIA clients use a server certificate, auth-user-pass and an embedded or local CA.
OPTIONS = set("""
client dev dev-type proto remote resolv-retry nobind persist-key
persist-tun cipher data-ciphers data-ciphers-fallback auth tls-client remote-cert-tls
auth-user-pass compress comp-lzo verb reneg-sec disable-occ fast-io tun-mtu
fragment mssfix explicit-exit-notify ping ping-restart keepalive remote-random
tls-version-min auth-nocache sndbuf rcvbuf route-delay keysize block-outside-dns
""".split())


def require(ok, message):
    if not ok:
        raise ValueError(message)


def check_size(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= MAX_SIZE,
            "Expected a regular, small profile or certificate file.")


def safe_name(name):
    require(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_. -]{0,126}", name),
            "Unsupported profile filename.")
    return name


def validate(folder):
    """Return the profile and referenced files, excluding unrelated data and passwords."""
    require(folder.is_dir() and folder.resolve() == folder.absolute(),
            "Use a real directory containing one current PIA .ovpn file.")
    configs = list(folder.glob("*.ovpn"))
    require(len(configs) == 1, "Provide exactly one PIA .ovpn file per VPN client.")
    config = configs[0]
    safe_name(config.name)
    check_size(config)
    files = [config]
    text = config.read_text(encoding="utf-8-sig")
    require("\x00" not in text and "\\" not in text, "Invalid profile encoding.")
    data = {}
    for key in ("ca", "crl-verify"):
        pattern = rf"(?ms)^<{key}>[ \t]*\n(.*?)^</{key}>[ \t]*$"
        match = re.search(pattern, text)
        if match:
            data[key] = match[1].encode()
            text = text[:match.start()] + "\n" + text[match.end():]
    keys = set()
    for line in text.splitlines():
        words = line.strip().split()
        if not words or words[0].startswith(("#", ";")):
            continue
        key = words[0]
        keys.add(key)
        if key in ("ca", "crl-verify"):
            require(len(words) == 2 and key not in data, "Ambiguous certificate reference.")
            file = folder / safe_name(words[1])
            check_size(file)
            files.append(file)
            data[key] = file.read_bytes()
            continue
        require(key in OPTIONS, "Unsupported directive. Use an unmodified provider profile.")
        if key == "remote":
            require(len(words) >= 3 and re.fullmatch(r"[A-Za-z0-9.-]+", words[1])
                    and words[2].isdigit() and 1 <= int(words[2]) <= 65535, "Invalid VPN endpoint.")
        elif key == "remote-cert-tls":
            require(words == [key, "server"], "Server certificate check is required.")
        elif key == "auth-user-pass":
            # The Binhex entrypoint writes this reference on first launch.
            require(words in ([key], [key, "credentials.conf"]),
                    "Provide credentials through Mediabox only.")
            require(not (folder / "credentials.conf").is_symlink(), "Linked credential file.")
    require({"client", "remote", "remote-cert-tls", "auth-user-pass"} <= keys and "ca" in data,
            "Profile is missing required VPN settings or CA certificate.")
    for key, pem in data.items():
        args = ["x509", "-checkend", "0"] if key == "ca" else ["crl", "-nextupdate"]
        result = subprocess.run(["openssl", *args, "-noout"], input=pem, capture_output=True, timeout=8)
        require(result.returncode == 0, "Unreadable or expired CA/CRL. Get a fresh PIA profile.")
        if key == "crl-verify":
            date = parsedate_to_datetime(result.stdout.decode().partition("=")[2].strip())
            require(date and date > datetime.now(timezone.utc), "Expired VPN revocation list.")
    return files


def provider_archive():
    with urllib.request.urlopen(URL, timeout=25) as r:
        require(r.geturl().startswith("https://"), "Provider URL must remain HTTPS.")
        blob = r.read(ARCHIVE_LIMIT + 1)
    require(len(blob) <= ARCHIVE_LIMIT, "Unexpected provider archive size.")
    return zipfile.ZipFile(io.BytesIO(blob))


def profile_names(archive):
    names = sorted(safe_name(n) for n in archive.namelist() if n.endswith(".ovpn") and "/" not in n)
    require(names and len(names) < 1000, "No supported PIA profiles found.")
    require(len({n.casefold() for n in names}) == len(names), "Ambiguous PIA profile names.")
    return names


def regions():
    """List selectable names from the provider without extracting any files."""
    with provider_archive() as archive:
        return [name[:-5] for name in profile_names(archive)]


def download(folder, region=None):
    if region is not None:
        requested = safe_name(region).casefold().removesuffix(".ovpn") + ".ovpn"
    with provider_archive() as archive:
        choices = profile_names(archive)
        if region is None:
            for index, name in enumerate(choices, 1):
                print(f"{index:3}  {name[:-5]}")
            selection = input("Select a PIA region by number or press Enter to cancel: ").strip()
            require(selection.isdigit() and 1 <= int(selection) <= len(choices), "No region selected.")
            selected = choices[int(selection) - 1]
        else:
            selected = next((name for name in choices if name.casefold() == requested), None)
            require(selected, "Unknown PIA region. Choose an exact profile name from the current list.")
        files = [selected] + [
            n for n in archive.namelist() if n.endswith((".crt", ".pem")) and "/" not in n
        ]
        require(len(files) <= 16, "Too many certificate files.")
        for name in files:
            path = folder / safe_name(name)
            with archive.open(name) as f:
                payload = f.read(MAX_SIZE + 1)
            require(len(payload) <= MAX_SIZE, "Profile file too large.")
            with path.open("xb") as f:
                f.write(payload)


def setup(target, source=None, region=None):
    require(target.absolute() == target.resolve(), "Refusing a linked VPN path.")
    require(source is None or region is None, "Choose a local profile or a PIA region.")
    if region is not None and any(target.glob("*.ovpn")):
        validate(target)
        return
    require(not target.exists() or (target.is_dir() and not any(target.iterdir())),
            "VPN directory is not empty. Existing files preserved.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as temp:
        stage = Path(temp) / "profile"
        stage.mkdir(mode=0o700)
        if source:
            for file in validate(source):
                shutil.copyfile(file, stage / file.name, follow_symlinks=False)
        else:
            download(stage, region)
        validate(stage)
        for file in stage.iterdir():
            file.chmod(0o600)
        # POSIX rename refuses replacement of a directory which gained files.
        stage.rename(target)


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("directory", type=Path, nargs="?")
    args.add_argument("--setup", action="store_true", help="Populate an empty target with a fresh profile")
    args.add_argument("--regions", action="store_true", help="List available PIA regions as JSON")
    choice = args.add_mutually_exclusive_group()
    choice.add_argument("--source", type=Path, help="Use this local profile directory instead of downloading")
    choice.add_argument("--region", help="Select one PIA region by exact profile name")
    opts = args.parse_args()
    if (opts.source or opts.region is not None) and not opts.setup:
        args.error("--source and --region require --setup")
    if opts.regions and (opts.directory or opts.setup):
        args.error("Use --regions alone")
    if not opts.regions and not opts.directory:
        args.error("Provide a directory or use --regions")
    try:
        if opts.regions:
            print(json.dumps(regions()))
            return 0
        if opts.setup:
            setup(opts.directory, opts.source, opts.region)
        validate(opts.directory)
        print("Profile and certificate files checked. Tunnel connectivity still needs verification.")
        return 0
    except (ValueError, OSError, EOFError, subprocess.SubprocessError, zipfile.BadZipFile, RuntimeError) as exc:
        print("VPN setup stopped.", exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
