# Mediabox2 · Docker web manager

[![Web manager](https://github.com/jamesvthompson/mediabox2/actions/workflows/web.yml/badge.svg?branch=web-manager)](https://github.com/jamesvthompson/mediabox2/actions/workflows/web.yml)

Choose a player, point it at your media and manage it from a phone or computer on your home network. Start with Jellyfin alone or pick from 51 applications. Only your selections and their dependencies run alongside the two management containers.

Use a trusted home network. Keep management and application ports off the public internet. If you are bringing an original Mediabox server across, read [Import an original Mediabox server](#import-an-original-mediabox-server) before installing.

## Install on Ubuntu Server 24.04

Sign in as a regular user with sudo access. Use a stable private IPv4 address and an always-mounted local disk for `~/mediabox-web`. Review [install.sh](install.sh), then run the command below for a new server. If your media is on another disk, [add your storage paths](#keep-your-existing-folders) before you choose the apps.

```bash
curl -fsSL https://raw.githubusercontent.com/jamesvthompson/mediabox2/web-manager/install.sh -o mediabox-install.sh && bash mediabox-install.sh
```

The installer asks before installing Docker Engine and the Compose plugin if missing. It builds both images on the server. No Git checkout, host application runtime, separate dashboard or Docker group membership is required. If Docker is already installed, use the local Engine and a current Compose v2 plugin. The worker ships its own Compose client for the application templates.

1. Open the printed HTTPS address. Compare the certificate fingerprint to the one printed by the installer before trusting the self-signed certificate. Keep the pairing code private.
2. Enter the one-use code and create the administrator password. Start with **Essential** for a single player or choose another preset. Open **Customize applications** for individual choices.
3. Select storage. Use the built-in `~/mediabox-web/appdata/content` folder or choose **Find existing folders**. Select a parent folder and confirm the matches you want. Review unmatched paths manually. Only the folders your apps use are created when you apply.
4. Check **Folder access by app** to see the server path, path inside each container and write permissions. Review the apps, ports and warnings, then apply once. You can close the browser while work runs.
5. Use **Set up Jellyfin** to create its separate first account and select libraries. For other apps, open the launcher and complete their own sign-in. Test a title from a second device. Check **Maintenance** for application connections.

| Starting point | Included applications |
| --- | --- |
| Essential | One player. Jellyfin is selected initially. Plex and Emby are available. |
| Standard | Player, Sonarr, Radarr, Prowlarr and one download client |
| Family | Standard plus Seerr for requests |
| Custom | Your own selection with dependencies included in review |

SABnzbd and NZBGet require a Usenet provider. The VPN clients require PIA credentials, a verified profile and host TUN support. Loading the provider region list contacts PIA. [Compare the software](ECOSYSTEM.md) and [review application connections](INTEGRATIONS.md). Hardware transcoding requires compatible host drivers, container support and the appropriate player settings. Start with software playback if unsure.

## Keep your existing folders

Use the downloaded installer with one `--storage` per existing media directory. The same command can add approved locations to an existing manager. For example, if media lives in `/media/content` and a mergerfs pool at `/media/movies` uses two disks, run

```bash
bash mediabox-install.sh --storage /media/content --storage /media/movies \
  --storage /media/easystore --storage /media/8tb
```

Mount disks on Ubuntu first. Approve the member disks for a pool under **Storage → Advanced storage**. Keep exact capitalization such as `TVShows` and `MP3`. The media and manager directories must be separate. The worker checks host mounts, selected folders and device identities before starting the media stack. If a drive is missing, restore it before starting apps. See [storage layouts](STORAGE.md) for additional read-only libraries, existing download queues and optional hardlinks.

### Import an original Mediabox server

Stop the old project and make an independent backup first. Use the same Ubuntu account. If the original media is in `~/mediabox/content`, run this after downloading the installer.

```bash
bash mediabox-install.sh --legacy "$HOME/mediabox" --storage "$HOME/mediabox/content"
```

Use your actual project path and supply each external media location with its own `--storage` option. Inside the old project, only `content` or a folder under it can be approved as writable storage. The old application folders stay read-only during import.

1. Choose **Import an existing Mediabox server**. Check detected services, paths, credentials and replacements for old request apps.
2. Confirm the import. The worker copies supported app data into the new project and leaves the media in place. Check playback, libraries, queues and watched history. Never run both projects against the same writable library.
3. Rerun `bash mediabox-install.sh --detach-legacy` to remove access to old settings. Media approvals stay active. Keep the old directory in place if it still contains your media.

Legacy MinIO objects need a separate export. Read the [recovery notes](RECOVERY.md) before migration.

## Everyday use

| Page | What you can do |
| --- | --- |
| Home | Open apps, finish first setup and inspect current work |
| Applications | Search the catalog, add or remove apps, update selected images, inspect logs, start or stop a service |
| Storage | Browse approved locations, add libraries, review free space and check disks |
| Maintenance | Check health, test encoding or VPN routing, review and apply supported connections, measure usage, create or restore backups |
| Settings | Choose refresh behavior, playback and retention preferences, change passwords and select household launchers |

The HTTPS menu and its private worker stay available. The default on-demand view refreshes when opened, on request and during jobs. Live refresh is optional. To turn off just the web page, run the first command below. Run the second when you want it back. An intentionally stopped web container cannot wake from a browser visit. Keep the worker available for storage checks at boot.

```bash
sudo docker compose -p mediabox-management -f "$HOME/mediabox-web/compose.yaml" stop web
sudo docker compose -p mediabox-management -f "$HOME/mediabox-web/compose.yaml" start web
```

Administrator and household access are separate. Household members see only the launchers you share. Each app still controls its own login and LAN access. Sharing settings do not restrict direct connections to app ports. The manager uses HTTPS. Some applications use HTTP on the LAN. Use trusted services on the same IP because HTTPS cookies are shared across ports.

## Maintenance and recovery

- Rerun the installer to upgrade the management images or refresh hardware and drive visibility. Reuse `--dir`, `--ip` and `--port` if customized. Wait for active jobs to finish first. Use `--revision` with a full reviewed commit ID for repeatable source selection. The installer preserves the administrator account, stored folder approvals and app data.
- The manager uses the separate Compose projects `mediabox-management` and `mediabox-media`. The web container holds TLS and login state. Only the private worker of the two management services has Docker access. Treat administrator access as control of the server. Some optional catalog apps also request Docker access. Read their warnings.
- An independent addition can start without interrupting playback. Other stack changes may briefly pause apps for an automatic verified backup. Updating pulls only selected images and retains saved digests for the others. Removing an app leaves its data. Automatic backup retention starts at three. Manual backups are retained separately.
- **Back up media and the management directory independently.** The application snapshots in `appdata/backups` include private settings, image locks, mount records and application directories. They exclude the media and management login. Keep backups private. Restore in Maintenance from the same host with the original disks attached. Check playback and connections afterward.
- If you lose access, run the installer with `--repair-code` from the original account and directory. This resets both web logins, including household access, and issues a new pairing code. It leaves player accounts and app data alone.
- Store the TLS fingerprint and login code privately. Renew the local certificate by rerunning the installer before expiration. Read the new fingerprint before accepting a changed certificate.

[Storage](STORAGE.md) · [Connecting apps](INTEGRATIONS.md) · [Hardware acceleration](HARDWARE.md) · [Backups and recovery](RECOVERY.md) · [Verification](TESTING.md)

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
