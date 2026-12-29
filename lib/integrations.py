"""Public service links and optional, additive local media application setup."""

import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import tempfile
from urllib.parse import urlencode


def _write_public(path, data):
    """Atomic replacement, including if an old file was a symlink."""
    if path.parent.is_symlink():
        raise ValueError("Dashboard directory cannot be a symlink")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.chmod(name, 0o644)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def dashboards(root, selected, env):
    """Rebuild from public metadata only. Never expose .env or Docker inventory."""
    root = Path(root)
    if (root / "homer").is_symlink():
        raise ValueError("Check the Homer path and remove legacy credential files")
    for old in ("env.txt", "mediaboxconfig.html", "ports.txt", "portmap.html"):
        (root / "homer" / old).unlink(missing_ok=True)

    active = set(selected) & {"dashy", "homer"}
    if not active:
        return
    if len(active) != 1:
        raise ValueError("Select only one dashboard")
    host = str(ipaddress.IPv4Address(env["IP_ADDRESS"]))
    dashy = "dashy" in active
    folder = root / ("dashy" if dashy else "homer")
    if folder.is_symlink():
        raise ValueError("Dashboard directory cannot be a symlink")
    groups = {"watch": "Watch and listen", "manage": "Library",
              "get": "Downloads and requests", "monitor": "Monitoring"}
    sections = {key: {"name": name, "items": []} for key, name in groups.items()}
    source = root
    if "MB_STORAGE" in env:
        from settings import SOURCE
        source = SOURCE
    assets = source / "homer_assets" / "icons"

    for module in sorted(set(selected)):
        if not re.fullmatch(r"[a-z0-9_-]+", module):
            raise ValueError("Invalid module ID")
        text = (source / "modules" / (module + ".yml")).read_text()
        meta = dict(re.findall(r"^# (\w+):[ \t]*(.*)$", text, re.M))
        group = meta.get("homer_group")
        url, name = meta.get("homer_url", ""), meta.get("homer_name", "")
        if group not in groups or not name or any(c in name for c in "<>"):
            continue
        if not re.fullmatch(r"https?://locip:[0-9]{1,5}(/[\w./-]*)?", url):
            continue
        item = {"title" if dashy else "name": name, "url": url.replace("locip", host),
                "target": "newtab" if dashy else "_blank", "icon": "fas fa-link"}
        icon = Path(meta.get("homer_icon", "")).name
        src = assets / icon
        if (re.fullmatch(r"[\w-]+\.png", icon) and src.is_file()
                and src.resolve() == source.resolve() / "homer_assets" / "icons" / icon):
            dst = folder / ("item-icons" if dashy else "icons") / icon
            _write_public(dst, src.read_bytes())
            item.pop("icon")
            item["icon" if dashy else "logo"] = (
                "" if dashy else "assets/icons/") + icon
        sections[group]["items"].append(item)
    rows = [s for s in sections.values() if s["items"]]
    doc = ({"pageInfo": {"title": "Mediabox"}, "sections": rows} if dashy
           else {"title": "Mediabox", "services": rows, "footer": False})
    _write_public(folder / ("conf.yml" if dashy else "config.yml"),
                  (json.dumps(doc, indent=2) + "\n").encode())


# Published UI ports match the application ports for these three services.
_APPS = {"sonarr": (8989, 3), "radarr": (7878, 3), "prowlarr": (9696, 1)}
_CLIENTS = {"sabnzbd": ("Sabnzbd", 8080), "qbittorrentvpn": ("QBittorrent", 8080),
            "delugevpn": ("Deluge", 8112), "nzbget": ("Nzbget", 6789)}


class _Review(Exception):
    """Only fixed, credential-free messages may be presented to the operator."""


def _key(root, app):
    sab = app == "sabnzbd"
    path = root / app / ("sabnzbd.ini" if sab else "config.xml")
    if path.resolve() != root.resolve() / app / path.name or not path.is_file():
        raise _Review(f"finish {app} setup and check its configuration file")
    with path.open(encoding="utf-8") as f:
        text = f.read(512 * 1024)
    pattern = r"^api_key\s*=\s*([\w-]{16,128})\s*$" if sab else r"<ApiKey>([\w-]{16,128})</ApiKey>"
    key = re.search(pattern, text, re.M | re.ASCII)
    if not key:
        raise _Review(f"check the {app} API key in its settings")
    return key[1]


def _request(ip, app, key, resource, body=None):
    """Direct local HTTP only. Ignore proxies, never follow redirects or log bodies."""
    port, version = _APPS[app]
    conn = http.client.HTTPConnection(ip, port, timeout=5)
    try:
        headers = {"X-Api-Key": key, "Content-Type": "application/json"}
        conn.request("GET" if body is None else "POST", f"/api/v{version}/{resource}",
                     None if body is None else json.dumps(body), headers)
        response = conn.getresponse()
        if response.status not in (200, 201, 204):
            # Expose only known non-sensitive field names for validation errors.
            fields = set()
            if response.status == 400:
                try:
                    errors = json.loads(response.read(65536))
                    fields = {row.get("propertyName","").lower() for row in errors}
                except (ValueError, AttributeError, TypeError):
                    pass
            known = fields & {"apikey","host","port","category","tvcategory","moviecategory","baseurl","username","password","version"}
            hint = ", ".join(sorted(known)) or "settings"
            raise _Review(f"{app} {resource} returned HTTP {response.status}. Check {hint}")
        data = response.read(2**20 + 1)
        if len(data) > 2**20:
            raise _Review("unexpectedly large API response")
        return json.loads(data) if data.strip() else None
    finally:
        conn.close()


def _sab_category(ip, key, category):
    """Create a missing dedicated category using SAB's API, never edit existing ones."""
    def post(mode, **params):
        conn=http.client.HTTPConnection(ip,8085,timeout=8)
        try:
            payload=urlencode(dict(mode=mode,apikey=key,output="json",**params))
            conn.request("POST","/api",payload,{"Content-Type":"application/x-www-form-urlencoded"})
            response=conn.getresponse()
            if response.status != 200:
                raise _Review("complete SABnzbd setup before connecting")
            return json.loads(response.read(1024*1024))
        finally:
            conn.close()

    def exists():
        cats=post("get_cats").get("categories")
        if not isinstance(cats,list):
            raise _Review("check SABnzbd API access and categories")
        return category in cats

    if not exists():
        post("set_config",section="categories",keyword=category,name=category,dir=category)
        if not exists():
            raise _Review("create the SABnzbd category "+category+" and retry")


def _field_map(obj):
    return {field["name"].lower(): field for field in obj["fields"]}


def _register(call, resource, implementation, target, values, apply, sab_ip=None):
    # Leave existing user configuration, including previous credentials, alone.
    app = resource == "applications"
    name = "Mediabox " + target
    def existing():
        conflict = False
        for row in call(resource):
            if row["implementation"].lower() == implementation.lower() or row["name"] == name:
                fields = _field_map(row)
                check = ("baseurl", "prowlarrurl") if app else ("host", "port")
                if (row["implementation"].lower() != implementation.lower()
                        or any(fields.get(k, {}).get("value") != values[k] for k in check)
                        or row.get("enable") is False or row.get("syncLevel") == "disabled"):
                    # A manager may also have an unrelated instance of the same client.
                    conflict = True
                    continue
                return True
        if conflict:
            raise _Review("existing connection differs or is disabled. Left unchanged")
        return False
    if existing():
        return "OK: matching entry already present. Credentials unchanged"
    if "password" in values and not values["password"]:
        if apply:
            return "Next: run connect interactively and enter this client's Web UI credentials"
        return "Plan: enter Web UI credentials, test connection and register"
    if not apply:
        return ("Plan: add missing SABnzbd category, test and register" if sab_ip
                else "Plan: test connection and register")
    schema = next((s for s in call(resource + "/schema")
                   if s["implementation"].lower() == implementation.lower()), None)
    if not schema:
        raise _Review("application schema unavailable")
    schema["name"] = name
    schema.pop("id", None)
    if app:
        schema["syncLevel"] = "addOnly"
    else:
        schema["enable"] = True
    fields = _field_map(schema)
    if implementation == "Sabnzbd":
        for category, value in (("tvcategory","tv-sonarr"),("moviecategory","movies-radarr")):
            if category in fields:
                if sab_ip:
                    _sab_category(sab_ip,values["apikey"],value)
                fields[category]["value"] = value
    for key, value in values.items():
        if key not in fields:
            raise _Review("installed API uses unfamiliar fields")
        if not value:
            raise _Review("supply the download client's Web UI credentials")
        fields[key]["value"] = value
    if call(resource + "/test", schema):
        raise _Review("check the connection in the application")
    call(resource, schema)
    if not existing():
        raise _Review("save could not be verified")
    return "OK: tested and registered"


def _folder(call, path, apply):
    def present():
        for row in call("rootfolder"):
            if row["path"].rstrip("/") == path:
                if row.get("accessible") is False:
                    raise _Review("root folder is inaccessible")
                return True
        return False
    if present():
        return "OK: root folder present"
    if not apply:
        return "Plan: add root folder"
    call("rootfolder", {"path": path})
    if not present():
        raise _Review("root folder could not be verified")
    return "OK: root folder added"


def next_steps(selected):
    """Manual tasks for this selection. Internal hostnames are for apps, not browsers."""
    selected = set(selected)
    players = []
    for name, port in (("plex", 32400), ("jellyfin", 8096), ("emby", 8096)):
        if name in selected:
            players.append(f"{name}:{port}")
            folders = ("/media/tv, /media/movies, /media/music and /media/misc" if name == "jellyfin"
                       else "/data/tvshows, /data/movies, /data/music and /data/misc")
            yield f"Next: {name} — select the libraries you use from {folders}"
    if selected & _CLIENTS.keys():
        yield "Next: check completed downloads at /data/completed and temporary files at /data/incomplete"
    if selected & {"delugevpn", "qbittorrentvpn"}:
        yield "Next: verify VPN routing and the kill switch before starting transfers"
    if "prowlarr" in selected:
        yield "Next: add and test your indexers in Prowlarr"
    managers = ", ".join(f"{name}:{_APPS[name][0]}" for name in ("sonarr", "radarr") if name in selected)
    if "seerr" in selected:
        player = " or ".join(players) or "your media server"
        yield f"Next: Seerr — select {player} and your libraries, then configure {managers or 'your managers'} and quality profiles"
    if "bazarr" in selected:
        yield f"Next: Bazarr — connect {managers or 'your managers'} and select subtitle languages"
    if "lidarr" in selected:
        yield "Next: Lidarr — choose /music and configure your indexers and download client manually"
    for name, path in (("navidrome", "/music"), ("audiobookshelf", "/audiobooks and /podcasts"),
                       ("komga", "/data")):
        if name in selected:
            yield f"Next: {name} — check the library at {path}"


def connect(root, selected, env, *, apply=False):
    """Check or add supported links. Call only for the running local project."""
    root = Path(root)
    result = []
    managers = {"sonarr": "/tv", "radarr": "/movies"}
    if 'MB_STORAGE' in env:
        import volumes
        managers = {s:volumes.manager_path(env, k) for s,k in volumes.MANAGERS.items() if s in managers}
    clients = sorted(set(selected) & _CLIENTS.keys())
    password_clients = set(clients) - {"sabnzbd"}
    if set(selected) & managers.keys():
        try:
            addr = ipaddress.IPv4Address(env["IP_ADDRESS"])
            if addr.is_unspecified or addr.is_multicast:
                raise ValueError
            ip = str(addr)
            with socket.socket() as sock:
                sock.bind((ip, 0))  # Don't send credentials to an arbitrary remote host.
        except (KeyError, ValueError, OSError):
            return ["Review: select an IPv4 address assigned to this host"]

    def report(label, fn, *args):
        try:
            status = fn(*args, apply)
        except _Review as exc:
            status = "Review: " + str(exc)
        except (ValueError, KeyError, TypeError, OSError, AttributeError, http.client.HTTPException):
            status = "Review: check app readiness, settings, permissions and API compatibility"
        state, msg = status.split(": ", 1)
        result.append(f"{state}: {label} — {msg}")

    def caller(app):
        return lambda resource, body=None: _request(ip, app, _key(root, app), resource, body)

    def indexer(app, apply):
        values = {"prowlarrurl": "http://prowlarr:9696", "apikey": _key(root, app),
                  "baseurl": f"http://{app}:{_APPS[app][0]}"}
        return _register(caller("prowlarr"), "applications", app, app, values, apply)

    def downloader(app, client, apply):
        implementation, port = _CLIENTS[client]
        fields = {"host": client, "port": port}
        if client == "sabnzbd":
            fields["apikey"] = _key(root, client)
        else:
            chosen = env.get("CLIENT_ID") or (client if len(password_clients) == 1 else None)
            fields["password"] = env.get("CLIENT_PASS") if chosen == client else None
            if client != "delugevpn":
                fields["username"] = env.get("CLIENT_USER") if chosen == client else None
        return _register(caller(app), "downloadclient", implementation, client, fields, apply, ip if client=="sabnzbd" else None)

    for app, path in managers.items():
        if app in selected:
            report(f"{app} {path}", _folder, caller(app), path)
            if "prowlarr" in selected:
                report(f"Prowlarr to {app}", indexer, app)
            for client in clients:
                report(f"{app} to {client}", downloader, app, client)
    if not result:
        result.append("OK: no automatic connections needed for this selection")
    result.extend(next_steps(selected))
    return result
