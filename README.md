# Mediabox

[![Web manager](https://github.com/jamesvthompson/mediabox2/actions/workflows/web.yml/badge.svg?branch=web-manager)](https://github.com/jamesvthompson/mediabox2/actions/workflows/web.yml)

Run and open your home server apps from a phone or computer. A **stack** is a group of Docker apps you manage together. Answer a few questions, choose a ready-made stack or [import an original Mediabox installation](#import-an-original-mediabox-server). Each stack has its own settings and controls.

The HTTPS web interface runs in its own Docker container and talks to a private worker container through a local socket. Of these two containers, only the worker controls Docker. The installer builds both images locally. No host application runtime or extra dashboard is required.

## Install on Ubuntu Server 24.04

This is the development candidate. Test with disposable data before using a live library. See the [release gates and rollback steps](RELEASE.md).

Use a regular account with sudo access, a stable private LAN address and an always-mounted local disk for `~/mediabox-web`. Keep management and application ports off the public internet. Download and review [install.sh](install.sh) before running it.

```bash
export MB_REPOSITORY=jamesvthompson/mediabox2
curl -fsSL https://raw.githubusercontent.com/$MB_REPOSITORY/web-manager/install.sh -o mediabox-install.sh
bash mediabox-install.sh
```

If Docker is missing the installer asks before installing Ubuntu Docker Engine and Compose. With an existing Docker installation, use the local Engine and Compose v2. To pick the address and port explicitly, add `--ip 192.168.1.20 --port 8443` using your server's address.

1. Open the HTTPS URL from the installer. Compare the certificate fingerprint with the one printed in the terminal before trusting the self-signed certificate.
2. Enter the one-use pairing code and create an administrator password. Keep both private. Administrator access can deploy code with control over the server.
3. To create a new stack, keep the suggested name (`my-stack` for the first stack) or open **Stack name** to give it a unique lowercase name. If you're moving an existing Mediabox server, choose **Import Mediabox**.

To install from a checkout, run `bash install.sh` in the repository. Keep the repository override above in the same terminal for all development commands. Without it, the standalone installer expects the versioned public release. Use `--revision` with a full commit ID to pin the source. A fork can set `MB_REPOSITORY=owner/repository` with its own `--revision`. Always verify the source before installing.

## Create a stack from applications

1. Choose **Guide me → Watch movies and TV** or pick a media setup under **Browse stacks**. [Server monitoring and individual apps](ECOSYSTEM.md) work independently without a player.
2. Choose one or more players from Plex, Jellyfin and Emby. None is preselected. Open **Help me choose** to compare them. They can share the same media folders.
3. Select optional **Add-ons** for downloads, household requests, subtitles, alerts, music or audiobooks. Ready-made stacks suggest features here. Clear all the boxes for playback alone.
4. The guided download and household request features require a download client. Choose one on the next screen, or skip both features if you don't have a provider.
5. Review the apps by purpose and use **Customize apps** to adjust them. Confirm any requested folders and credentials, then check the final plan, ports, permissions and warnings before installing.

Choose **Mediabox classics** on the add-ons screen for individual tools from the original project. You can also filter **Customize apps** or **Settings → Add apps** by that name. To bring over existing settings, start with **Import Mediabox** instead.

**Sync my watch history** appears when you select multiple players. **Choose my video quality** appears with Sonarr or Radarr. Both are optional and require setup in the app. See [application connections](INTEGRATIONS.md).

## Choose how much to install

Use **Essential** for players and folders, **Recommended** for the guided add-ons, or **Advanced** for live TV, private access, monitoring and download options. No player is preselected.

Open **Advanced stacks** in the guide or template browser to start with family photos, a digital filing cabinet, server health, live TV or private remote access. Only the live TV template requires a player. For an existing stack, add the new tools from **Settings → Add apps**.

The five additional guides work without a player. Choose a project by what you want to accomplish.

| Project | Included | Optional |
| --- | --- | --- |
| Personal cloud | Syncthing and FileBrowser Quantum | Private Syncthing access through Tailscale |
| Digital library | Calibre-Web Automated, Komga and Audiobookshelf | Customize formats and folders |
| Home office | Paperless-ngx and Syncthing | Office files and emails through Apache Tika and Gotenberg |
| Family organizer | Mealie | Photo and video backups with Immich |
| Server protection | Duplicati, Scrutiny, Gotify and Uptime Kuma | Select physical disks and configure remote storage |

- [Files, books, recipes and Office support](EXTRAS.md)
- [Advanced apps and managed dependencies](ADVANCED.md)
- [Private remote access and VPN downloads](NETWORK.md)
- [Live TV, alerts, disk health, file management and extraction](TOOLS.md)

## Open and manage your apps

After installation, **Your apps** shows the stack's app links. Select an app to open it in a new tab and finish its own sign-in or setup. Returning to the manager's base URL opens the last catalog stack you visited in this browser when available. Use **Stacks** to switch or add projects.

Expand **Finish setting up your apps** below the links. Complete sign-ins, test connections and choose backup settings. For media stacks, check playback on another device. Mark each task done as you finish it. The checklist hides when complete. Open **Settings → Setup checklist** to revisit it. For a server-only app, choose **How to open** and enter your Ubuntu username. Copy the SSH command to your own computer and open the local link while the tunnel is running. The app stays private. If a task fails, open it for suggested steps and diagnostics.

The review displays CPU, RAM, free space, GPU selection and ports. Fresh media stacks can connect supported library apps automatically. Original imports and reused app folders keep their settings. Any links requiring sign-in remain in the checklist.

Use **Settings → Add apps** to browse the catalog. To replace your only media server, add its replacement first.

**Settings → Check for updates** checks the current image tags without downloading layers or restarting apps. Choose **Review available updates** to update the changed apps and their managed services, or use **Maintenance → Update applications** for a full refresh. Most apps use `latest`. Each installation records the exact image digest so unrelated edits keep the same image. A check of a versioned tag will miss releases published only under a different tag.

### Plex and Plex Pass

1. Select Plex and choose **Latest**, **Public** or **Plex Pass · Beta**. Change it later in **Settings → Server settings → Playback**. Latest uses the server bundled with the image. Public and Beta check for server downloads when Plex starts, independently of image checks.
2. Wait until Plex is running. Open **Plex account** from the setup checklist or the menu beside Plex. If the server is already linked, keep its existing account.
3. Sign in at [plex.tv/claim](https://www.plex.tv/claim) with the account that should own this server. Paste the short-lived `claim-…` code into the masked box and select **Claim Plex**. Mediabox submits the code once, waits up to 90 seconds and checks the same server for confirmation. If a reply is lost, reopen **Plex account** before generating another code. Mediabox keeps this code out of its saved settings and task history. Plex stores its own account state, so keep your backups private.
4. For Beta, use an active Plex Pass account. After linking, restart Plex when nobody is watching. Reopen **Plex account** to check the server version. If the code expires, request a fresh one. Original `PMSTAG=plexpass` imports select Beta.

See [security and privacy](SECURITY.md) and [checks for your own server](FIELD-TESTING.md).

Only one application can publish the same address, port and protocol at a time. Catalog templates supply standard ports. Choose **Advanced** to register your own Compose project with custom ports, builds or networks. [See how Mediabox handles conflicts and checks releases.](ECOSYSTEM.md#conflicts-and-maintenance)

- [Compare stacks and apps](ECOSYSTEM.md)
- [Storage and multiple drives](STORAGE.md)
- [Application connections](INTEGRATIONS.md)
- [Hardware acceleration](HARDWARE.md)
- [VPN profiles](ovpn/README.md)

## Register a Compose project

Approve a dedicated trusted folder on the server. Use one `--project` argument per project. The folder must already exist. Review every file, environment setting, image, build context and mount before approval. Keep each project separate from the manager, storage approvals and legacy folders.

```bash
bash mediabox-install.sh --project /srv/projects/photos --project /srv/projects/monitoring
```

1. Open **Stacks → Advanced → Use Docker Compose**. Select the folder and match the original project name if it is already running.
2. Confirm the file order, profiles and optional environment filename. Use relative filenames within the approved folder. The default environment file is `.env` when present. Make required variables explicit because the worker cannot inherit your interactive shell.
3. Review services, permissions, ports and mounts. **Register** records the configuration and leaves containers alone. **Deploy** reads the source files and runs Compose. **Update** pulls available images first.
4. Use service or stack controls for Start, Stop, Restart and Logs. The manager respects the project's restart policies. **Forget stack** removes the registration while keeping source files, containers and saved configurations. Remove the worker's folder access separately with `--remove-project /srv/projects/photos`.

The worker mounts approved project folders read-only. Docker itself can still grant deployed containers write access to host paths requested by Compose. Use only trusted projects. **Advanced** also lists detected projects that the manager doesn't control. The worker checks project ownership and rechecks the rendered model before applying a plan. Services removed from a definition are left in place for manual review.

Keep Compose files, local build inputs, configuration and secret files available to the worker. Bind mount sources must exist on the Docker host. Projects relying on external local paths, interactive credentials, remote Docker contexts or features unsupported by the bundled Compose client may need adjustment. Edit Compose files on the server, then review and deploy again. To change the list of files, profiles or environment filename, forget the registration and register again.

**Compose configuration backups** contain resolved settings, which may include credentials. They exclude application data, named volumes, databases, images, build sources and external files. Back up those separately. Restore redeploys a saved configuration and preserves your source files. A later Deploy reads those files again. The manager leaves existing Compose projects stopped across a manager restart unless Docker itself starts them.

## Keep your existing folders

Catalog applications can use the stack's default content directory or approved paths on the host. Mount all drives first. Approve each external location with `--storage`. Use the original capitalization and paths when moving an existing library.

```bash
bash mediabox-install.sh --storage /media/content --storage /mnt/library
```

In the stack choose **Find existing folders**, check the suggested matches and verify each app's read and write access. Only selected folders are prepared. For pooled disks review [storage requirements](STORAGE.md).

## Import an original Mediabox server

The importer targets [tom472/mediabox](https://github.com/tom472/mediabox). Back up the original installation independently. Stop the original project, leave its directory in place and use the same Ubuntu account. For the original default content layout, run the following command after downloading the installer.

```bash
bash mediabox-install.sh --legacy "$HOME/mediabox" --storage "$HOME/mediabox/content"
```

Replace these examples with your actual paths. Add `--storage` for each required external media location. The old installation is mounted read-only except for explicitly approved content folders. Do not grant the old directory as a Compose project.

1. Choose **Import Mediabox** and a new project name. Select the applications to copy. Review any services requiring manual handling. Supply missing credentials and original encryption keys as needed.
2. Confirm the paths, settings and ports in the preview. The importer reads the original files as data, copies selected application directories and leaves media in place. It rechecks settings, storage and the stopped project before accepting the copy. If they change, stop the original project and review a new plan. MinIO objects need a separate export. The newer Speedtest tracker uses separate data. Check Duplicati sources and scheduled jobs before resuming them.
3. Check application logins, libraries, download queues and integrations. Keep the old project stopped to avoid conflicting writes. Rerun `bash mediabox-install.sh --detach-legacy` to remove access to old settings. Media approvals remain in effect.

The importer expects one original Compose file and its original `.env`. Customized layouts may need manual mapping. Preserve the original and any incomplete copies if a migration fails. See [recovery](RECOVERY.md) before retrying.

## Manage and maintain

- Use the administration account only on your trusted LAN. Household access exposes explicitly shared catalog launchers. Each application still handles its own login.
- Refresh status on demand or turn on live refresh while viewing the web interface. One management operation runs at a time. Submitted jobs continue if you close the page.
- Protect the whole management directory, especially the worker's resolved configuration and snapshots. [Catalog backups](RECOVERY.md) include supported application folders and settings. Back up media and the manager separately.
- In **Maintenance**, check for newer application images or download a report that excludes logs, addresses, paths and credentials. The launcher shows notices about failed tasks, unhealthy apps, storage, backups and updates.
- Choose **Maintenance → Backup settings** to [schedule backups and protect a verified copy off the server](BACKUPS.md). Each catalog stack has its own schedule. Duplicati requires separate destination and encryption setup.
- To update the manager, follow the [staging and rollback guide](RELEASE.md). Keep mounted storage available. Use `--repair-code` to reset management logins and issue a new pairing code if necessary.
- See [verification and test coverage](TESTING.md) for the Ubuntu, browser and application checks.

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
