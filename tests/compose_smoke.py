"""Native Compose validation plus live CLI checks on a disposable Ubuntu runner."""
import http.client
import json
import os
from pathlib import Path
import pty
import shutil
import subprocess
import sys
import tempfile
import time

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE / "lib"))
import settings
import hardware


def render(root, selected, gpu="none", preset=False):
    env = settings.defaults(root, "127.0.0.1", "127.0.0.0/8")
    env.update({k: "ci-dummy-value-2026" for k in settings.KEYS - env.keys()})
    env.update(MEDIABOX_SERVICES=" ".join(selected), PLEX_GPU=gpu, JELLYFIN_GPU=gpu)
    args = ["docker", "compose", "-p", "mediabox", "-f", "compose.base.yml"]
    for name in selected:
        for file in hardware.fragments(env, name):
            args.extend(["-f", f"modules/{file}.yml"])
        if gpu in ('intel','amd') and name in hardware.PLAYERS:
            env[name.upper()+'_RENDER_DEVICE'] = '/dev/dri/renderD129'
            env[name.upper()+'_RENDER_GID'] = '122'
    result = subprocess.check_output(args + ["config", "--format", "json"],
                                     env={**os.environ, **env}, cwd=root, timeout=30)
    services = json.loads(result)["services"]
    assert sorted(services) == sorted(selected), (selected, list(services))
    bindings = set()
    for name, spec in services.items():
        if name in hardware.PLAYERS and gpu in ('intel', 'amd'):
            assert 'renderD129' in str(spec['devices']) and '122' in spec['group_add']
        elif name in hardware.PLAYERS and gpu=='nvidia':
            assert spec['deploy']['resources']['reservations']['devices'][0]['driver']=='nvidia'
        else:
            assert not spec.get('devices') or name in ('delugevpn','qbittorrentvpn')
        for p in spec.get("ports", []):
            binding = (p["host_ip"], p["published"], p["protocol"])
            assert binding not in bindings, (selected, binding)
            bindings.add(binding)
        for mount in spec.get("volumes", []):
            if preset:
                assert "docker.sock" not in mount.get("source", ""), name
            if mount["target"] == "/config" and name in {"sonarr", "radarr", "plex", "jellyfin"}:
                assert mount["source"] == str(root / name), (name, mount)
    if "plex" in services:
        assert "ALLOWED_NETWORKS" not in services["plex"].get("environment", {})


def matrix(root):
    apps = settings.catalog(root)
    count = 0
    for name, meta in apps.items():
        if meta.get("risk") == "blocked":
            render(root, [name])
        else:
            render(root, settings.resolve([name, name], apps))
        count += 1
    for server in ("plex", "jellyfin", "emby"):
        for gpu in (hardware.MODES if server in hardware.PLAYERS else ("none",)):
            for tier in ("essential", "standard", "family"):
                for client in (settings.CLIENTS[:1] if tier == "essential" else settings.CLIENTS):
                    items = settings.preset(tier, server, client)
                    assert settings.resolve(items, apps) == items
                    render(root, items, gpu, True)
                    count += 1
    print(f"{count} native Compose configurations passed", flush=True)


def wait_for(ip, port, path, marker):
    deadline = time.monotonic() + 100
    while time.monotonic() < deadline:
        conn = http.client.HTTPConnection(ip, port, timeout=4)
        try:
            conn.request("GET", path)
            response = conn.getresponse()
            if response.status == 200 and marker in response.read(65536):
                print(f"Ready on {port}{path}", flush=True)
                return
        except (http.client.HTTPException, OSError):
            pass
        finally:
            conn.close()
        time.sleep(2)
    raise TimeoutError(f"No expected HTTP response on {port}{path}")


def stats(containers):
    subprocess.run(["docker","stats","--no-stream","--format","{{.Name}} {{.CPUPerc}} {{.MemUsage}}",
                    *containers.values()],check=True,timeout=30)


def menu_preview(root):
    """Use the Bash launcher and the interactive text editor up to final approval."""
    master, slave = pty.openpty()
    try:
        host = next(iter(settings.addresses()))
        answers = ['install','custom','Media Servers','jellyfin','done','apply','keep','n','','quit']
        os.write(master, ('\n'.join(answers)+'\n').encode())
        out = subprocess.check_output([str(root/'mediabox.sh'),'--ip',host],cwd=root.parent,
                                      stdin=slave,env={**os.environ,'TERM':'dumb'},text=True,timeout=30)
        assert 'Add: jellyfin' in out and 'Cancelled.' in out
    finally:
        os.close(master)
        os.close(slave)
    library = root.parent/'Existing Library'
    for name in ('Movies','TVShows','MP3'):
        (library/name).mkdir(parents=True)
    out = subprocess.check_output([str(root/'mediabox.sh'),'plan','--preset','essential',
                                   '--server','plex','--media-root',str(library)],
                                  cwd=root.parent,stdin=subprocess.DEVNULL,text=True,timeout=30)
    for name in ('Movies','TVShows','MP3'):
        assert str(library/name) in out
    assert not (library/'downloads').exists()
    print('Menu cancellation and existing library preview passed',flush=True)


def lifecycle(root):
    def cli(*args):
        print("Running", *args, flush=True)
        subprocess.run([str(root / "mediabox.sh"), *args], cwd=root.parent,
                       stdin=subprocess.DEVNULL, timeout=300, check=True)

    def containers():
        out = subprocess.check_output([
            "docker", "ps", "-a", "--filter", "label=com.docker.compose.project=mediabox",
            "--format", '{{.Label "com.docker.compose.service"}} {{.ID}}'
        ], text=True)
        return dict(line.split() for line in out.splitlines())

    assert not containers(), "A previous Mediabox project exists on this runner"
    try:
        cli("doctor")
        if not os.environ.get("MEDIA_TIER"):
            menu_preview(root)
        assert not containers() and not (root/".env").exists()
        if os.environ.get("MEDIA_TIER")=="migration":
            source=root.parent/"older"
            source.mkdir()
            for p in ["tv","movies","downloads","music","misc","jellyfin"]:
                (source/p).mkdir()
            (source/".env").write_text("DLDIR=downloads\nTVDIR=tv\nMOVIEDIR=movies\nMUSICDIR=music\nMISCDIR=misc\n")
            (source/".mediabox_state").write_text('INSTALLED_SERVICES="jellyfin"\n')
            (source/"docker-compose.yml").write_text("services:\n  jellyfin:\n    image: jellyfin/jellyfin\n")
            (source/"jellyfin"/"sentinel").write_text("legacy settings")
            (source/"movies"/"fixture.txt").write_text("media")
            cli("import",str(source),"--yes")
            host=settings.read_env(root/".env")["IP_ADDRESS"]
            wait_for(host,8096,"/System/Info/Public",b"Version")
            assert (root/"jellyfin"/"sentinel").read_text()=="legacy settings"
            assert (source/"jellyfin"/"sentinel").read_text()=="legacy settings"
            assert (source/"movies"/"fixture.txt").read_text()=="media"
            assert settings.read_env(root/".env")["MOVIEDIR"]==str(source/"movies")
            print("Legacy fixture import and preserved media passed",flush=True)
            return
        if os.environ.get("MEDIA_TIER")=="family":
            cli("install","--preset","family","--server","plex","--client","sabnzbd","--yes")
            host = settings.read_env(root / ".env")["IP_ADDRESS"]
            assert len(containers())==6
            wait_for(host,32400,"/identity",b"MediaContainer")
            tool = ["docker","exec","--user","plex",containers()["plex"],
                    "/usr/lib/plexmediaserver/Plex Transcoder","-hide_banner","-encoders"]
            codecs = subprocess.check_output(tool,text=True)
            assert all(codec in codecs for codec in ("mjpeg","h264_vaapi","h264_nvenc"))
            cli("gpu-test","--gpu","none")
            wait_for(host,5055,"/api/v1/settings/public",b"{")
            for port in (8989,7878,9696):
                wait_for(host,port,"/ping",b"OK")
            stats(containers())
            cli("doctor")
            cli("backup","--yes")
            print("Six-service family passed",flush=True)
            return
        if os.environ.get("MEDIA_TIER")=="standard":
            cli("install","--preset","standard","--server","jellyfin","--client","sabnzbd","--yes")
            env = settings.read_env(root / ".env")
            host = env["IP_ADDRESS"]
            expected = {"jellyfin","sabnzbd","sonarr","radarr","prowlarr"}
            assert set(containers())==expected
            wait_for(host,8096,"/System/Info/Public",b"Version")
            for port in (8989,7878,9696):
                wait_for(host,port,"/ping", b"OK")
            shared=Path(env["DLDIR"])/"completed"/"sample.txt"
            shared.write_text("import fixture")
            for name in ["sabnzbd","sonarr","radarr"]:
                cid=containers()[name]
                assert subprocess.check_output(["docker","exec",cid,"cat","/data/completed/sample.txt"])==shared.read_bytes()
            cli("doctor")
            cli("connect","--yes")
            second = subprocess.check_output([str(root/"mediabox.sh"),"connect","--yes"],
                                             cwd=root.parent,text=True,stdin=subprocess.DEVNULL)
            print(second,flush=True)
            assert second.count("matching entry already present")==4
            assert second.count("root folder present")==2
            stats(containers())
            cli("backup","--yes")
            print("Five-service stack and completed download mapping passed",flush=True)
            return
        cli("install", "--preset", "essential", "--server", "jellyfin", "--keep-backups","1","--yes")
        env = settings.read_env(root / ".env")
        host = env["IP_ADDRESS"]
        assert set(containers()) == {"jellyfin"}
        wait_for(host, 8096, "/System/Info/Public", b"Version")
        stats(containers())
        fixture = Path(env["MOVIEDIR"]) / "fixture.srt"
        fixture.write_text("1\n00:00:00,000 --> 00:00:01,000\nMediabox sample\n")
        cid = containers()["jellyfin"]
        cli("gpu-test","--gpu","none")
        cli("benchmark","--samples","2")
        assert json.loads((root/'.benchmark.json').read_text())['apps']['jellyfin']['memory_mib']>0
        cli("backups")
        from playback import check_playback
        check_playback(host,cid,env["MOVIEDIR"],root)
        subprocess.run(["docker", "cp", f"{cid}:/media/movies/fixture.srt",
                        str(root / "roundtrip.srt")], check=True)
        assert (root / "roundtrip.srt").read_bytes() == fixture.read_bytes()
        cli("add", "homer", "--yes")
        assert set(containers()) == {"jellyfin", "homer"}
        wait_for(host, 80, "/assets/config.yml", b"Jellyfin")
        cli("status")
        cli("remove", "homer", "--yes")
        assert set(containers()) == {"jellyfin"}
        wait_for(host, 8096, "/System/Info/Public", b"Version")
        cli("backup","--yes")
        checkpoint=max((root/"backups").glob("*/manifest.json"),key=lambda f:f.stat().st_mtime_ns).parent
        cli("update","--yes")
        cli("backups")
        assert checkpoint.is_dir() and not checkpoint.name.startswith('auto-')
        assert len(list((root/'backups').glob('auto-*/manifest.json')))==1
        print("Automatic rotation retained the manual checkpoint",flush=True)
        cli("stop")
        cli("start")
        cli("restore",str(checkpoint),"--yes")
        wait_for(host, 8096, "/System/Info/Public", b"Version")
        cli("reset", "--yes")
        assert not containers()
        assert fixture.read_text().endswith("Mediabox sample\n")
        print("Disposable lifecycle and media preservation passed", flush=True)
    finally:
        for name, cid in containers().items():
            info = json.loads(subprocess.check_output(["docker", "inspect", cid]))[0]
            if info["Config"]["Labels"].get("com.docker.compose.project.working_dir") == str(root):
                state = info["State"]
                print(name, state["Status"], state["ExitCode"], state.get("Health", {}).get("Status"))
                subprocess.run(["docker", "rm", "-f", cid], check=True)


if __name__ == "__main__":
    if os.getenv("GITHUB_ACTIONS") != "true" or os.getenv("RUNNER_ENVIRONMENT") != "github-hosted":
        raise SystemExit("Run only on a disposable GitHub-hosted runner.")
    if os.getenv("DOCKER_HOST") or subprocess.check_output(
            ["docker", "context", "show"], text=True).strip() != "default":
        raise SystemExit("Expected the local Docker daemon on a fresh runner.")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp:
        root = Path(temp) / "mediabox"
        root.mkdir()
        for folder in ("modules", "lib", "homer_assets", "ovpn"):
            shutil.copytree(SOURCE / folder, root / folder)
        for file in ["compose.base.yml", *[f.name for f in SOURCE.glob("*.sh")]]:
            shutil.copy2(SOURCE / file, root / file)
        if not os.environ.get("MEDIA_TIER"):
            matrix(root)
        lifecycle(root)
