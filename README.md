# Mediabox · rebuild

[![Ubuntu checks](https://github.com/jamesvthompson/mediabox2/actions/workflows/rebuild.yml/badge.svg?branch=rebuild)](https://github.com/jamesvthompson/mediabox2/actions/workflows/rebuild.yml)

Run a personal media server on Ubuntu. Choose a player, decide whether you want library automation, and review the exact apps, disks and ports before anything starts. Mediabox runs only while you use it. Docker Compose manages the containers.

**Rebuild branch for evaluation.** Keep an existing server intact while you test a separate checkout. Read [migration and recovery](RECOVERY.md) before moving an existing installation. If you used the old Homer setup, restrict access to its old files and rotate any service credentials it displayed. The new checkout cannot remove copies on an old server.

| Start here | Services | What runs |
| --- | ---: | --- |
| Essential | 1 | Plex, Jellyfin or Emby |
| Standard | 5 | Your player, Sonarr, Radarr, Prowlarr and one download client |
| Family | 6 | Standard plus Seerr for household requests |
| Custom | Your choice | Select individual apps by category. Add extras later. |

SABnzbd and NZBGet support Usenet. qBittorrent VPN and Deluge VPN require PIA and a verified [OpenVPN profile](ovpn/README.md). Standard and Family start one client. You can add another. [Explore the catalog and tradeoffs](ECOSYSTEM.md).

## New installation

On a **fresh Ubuntu Server 24.04** machine, sign in as your regular sudo user on a trusted LAN. Run this from your home directory with curl installed.

```bash
curl -fsSL https://raw.githubusercontent.com/jamesvthompson/mediabox2/rebuild/bootstrap.sh -o mediabox-bootstrap.sh && bash mediabox-bootstrap.sh
```

[Review the script](bootstrap.sh) before running it. It lists missing packages and asks before installing them or granting this user administrator-level Docker access. It uses Ubuntu's Docker and Compose packages on a clean system and keeps an existing Docker installation. It clones this branch into `~/mediabox-rebuild`, checks the host and starts setup. If Docker access changed, sign in again for future commands. Keep service ports off the public internet.

1. **Choose your apps.** For playback alone, accept Essential and Jellyfin. Choose Plex or Emby if you already use them. Add automation later from the menu.
2. **Choose your storage.** Keep the local content folder, select a mounted drive by free space, enter one library parent, or choose each folder separately. Mediabox never formats or mounts a drive. See the example below for existing media.
3. **Review and approve.** Confirm the LAN address, storage paths, apps, ports and backup policy. Software encoding works without a GPU. [Optional hardware acceleration](HARDWARE.md) requires host drivers and player settings.
4. **Finish setup.** Choose the walkthrough to create a new Jellyfin account and add selected libraries, or complete first sign-in in your browser. Try a title from another device. For an automated stack, follow the [connection guide](INTEGRATIONS.md).

Return to the menu with `mediabox` after signing in again, or `~/mediabox-rebuild/mediabox.sh`. The bootstrap adds a shortcut when `~/.local/bin/mediabox` is free. Running it again on a configured checkout checks the server and shows status. It does not update Git or reinstall the apps.

### Manual installation

If you already manage [Docker Engine and the Compose plugin](https://docs.docker.com/engine/install/ubuntu/), use the regular Docker account. A plain text menu works without Whiptail. Use `:q` at text prompts or Ctrl+C to cancel.

```bash
sudo apt install git python3 whiptail iproute2 util-linux openssl curl
git clone --branch rebuild --single-branch https://github.com/jamesvthompson/mediabox2.git mediabox-rebuild
cd mediabox-rebuild
./mediabox.sh doctor
./mediabox.sh
```

### Already have a library?

For one library root, preview the folders before installing. For example, if your movies, TV shows, music and downloads all live under `/media/library`, use the following commands in a fresh checkout. Substitute your actual mounted directory.

```bash
./mediabox.sh plan --preset essential --server plex --media-root /media/library
./mediabox.sh install --preset essential --server plex --media-root /media/library
```

The installer recognizes existing `movies`, `tv`, `music`, `downloads` and `misc` directories regardless of capitalization. It also recognizes `TVShows`, `TV Shows` and `MP3`. Missing folders use the lowercase defaults. If more than one name matches, choose individual paths in the menu. The preview does not create folders. No existing library is moved. To keep existing server settings and watched history, use the [migration guide](RECOVERY.md).

The final screen shows browser links and library paths inside each player. An address marked **server only** opens on the Docker host. For a headless server, use a trusted SSH tunnel. For example, `ssh -L 9443:127.0.0.1:9443 user@server` forwards Portainer to `https://127.0.0.1:9443` on the client. Keep the SSH session open while using it.

## Everyday commands

From the checkout, run `./mediabox.sh` for the menu. The old `mediabox2.sh` entry point remains supported.

```bash
./mediabox.sh catalog
./mediabox.sh plan --preset essential --server jellyfin
./mediabox.sh install --preset standard --server plex --client sabnzbd
./mediabox.sh status
./mediabox.sh doctor
./mediabox.sh connect
./mediabox.sh add bazarr
./mediabox.sh remove bazarr
./mediabox.sh replace homer dashy
./mediabox.sh settings
./mediabox.sh logs sonarr
./mediabox.sh restart sonarr
./mediabox.sh backup
./mediabox.sh update
```

These are separate examples. Run install only on a clean checkout. Changing a service selection keeps removed application directories. Replace changes the selected containers only. Migrate any incompatible application data separately. The old install-everything shortcut has been retired because the catalog includes mutually exclusive dashboards, privileged utilities and retired apps. Use Custom or supply exact service IDs, for example `./mediabox.sh install jellyfin sonarr prowlarr sabnzbd`.

- **Review** with `plan`. It does not pull images, write an active configuration or start containers. It may create the private activity log and operation lock.
- **Start and stop** with `start`, `stop` or `restart`, optionally followed by selected services. Use `rebuild` to reapply definitions at saved image versions. Use `update` to pull new images. Neither updates Git source.
- **Protect data.** Changes to an installed stack pause services for a verified local backup. Allow space for the entire app data copy. New installs keep three automatic restore points. Existing installs and imports keep all by default. Manual backups stay protected. Keep off-host copies. Media libraries need independent backups. Use `restore /path/to/snapshot` to recover. Reset backs up and removes project containers and archives the settings. It retains bind-mounted data.
- **Automation.** Use `--yes` only with a reviewed selection. Adding legacy or admin modules without prompts also requires `--allow-risk`. Enter new passwords interactively. Do not put credentials in command arguments. Use `--project` for a new distinct Compose project and `--ip` for a specific local address. Check port conflicts when multiple projects share a host.
- **Troubleshooting.** Run `status`, `doctor` and `logs SERVICE`. The installer checks new port bindings before pulling images. If a port is busy, identify the existing owner before making changes. On a host with several IPv4 addresses, include `--ip` for unattended installation or import. The local install.log records operations. Debug mode prints command structure. Application logs can contain sensitive values. Redact them before sharing.

## First-run and maintenance tools

| Command | What it does |
| --- | --- |
| `./mediabox.sh setup` | Resume first sign-in, review folders and add supported connections with approval |
| `./mediabox.sh drives` | List mounted media disks, free space and write access |
| `./mediabox.sh vpn-check` | With permission, compare public IPv4 addresses and inspect tunnel, firewall, DNS and IPv6 routes. [Limits and privacy](ovpn/README.md) |
| `./mediabox.sh gpu-test` | Run a short synthetic encode in Plex or Jellyfin. [GPU guide](HARDWARE.md) |
| `./mediabox.sh backups` | Preview space requirements and eligible automatic backups. Change retention in Settings |
| `./mediabox.sh benchmark --samples 3` | Measure per-app CPU, memory and local TCP connection time |

Mediabox takes a brief sample when apps are installed, changed or updated. Run the benchmark again after library scans settle. It keeps only the latest measurement in the private `.benchmark.json` and compares memory for matching apps and measurement type. Choose 1–10 samples. TCP time measures connection setup. Use playback on your intended devices to evaluate streaming quality. No monitoring service runs in the background.

## How it works

The Bash entry point launches Python 3 with its standard library. No pip packages, yq binary, new daemon, dashboard or management database are required. The private .env contains JSON-quoted settings and the service selection. The launcher reads it as data, supplies values to Compose, and selects the root base file followed by the required fragments. Use the launcher for lifecycle operations. Bare docker compose commands lack that file list.

The generated .mounts.json records storage identity. The .images.json override records the deployed image digests. Keep all three files together. On a host with removable drives, configure the operating system to mount them before Docker starts. Installer checks cannot intercept Docker's independent restart policies at boot.

| Guide | Covers |
| --- | --- |
| [Application choices](ECOSYSTEM.md) | Optional apps, retired images and administration |
| [Connections](INTEGRATIONS.md) | Credentials, root folders and dashboard setup |
| [Recovery](RECOVERY.md) | Read-only legacy check, copy, backup and restore |
| [VPN](ovpn/README.md) | Profile selection and tunnel checks |
| [Hardware](HARDWARE.md) | Encoder setup and checks for Intel, AMD and NVIDIA |
| [Testing](TESTING.md) | Automated coverage, remaining hardware and account tests |

## Attribution

Based on the original [Mediabox by Tom Morgan](https://github.com/tom472/mediabox). Retains the project’s existing MIT license and attribution. Third-party applications have their own licenses.

## Disclaimer

THIS SOFTWARE IS PROVIDED "AS IS" AND ANY EXPRESSED OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE REGENTS OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

## License

MIT License

Copyright (c) 2026 Mediabox

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
