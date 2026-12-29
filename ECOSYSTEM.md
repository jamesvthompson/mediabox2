# Choosing applications

Each stack has a name and its own service controls. You can run an existing Compose project alongside any number of catalog stacks. Plan distinct host ports and writable storage for each stack.

| Starting point in Stacks | Best fit |
| --- | --- |
| **Choose applications** | Select individual catalog apps or a collection and let the manager prepare storage and settings. |
| **Use Docker Compose** | Keep your own project files, services, profiles, networks, volumes and builds. Approve a trusted project folder with `--project` first. |
| **Import Mediabox** | Copy selected applications from an original [tom472/mediabox](https://github.com/tom472/mediabox) server. Follow the [migration instructions](README.md#import-an-original-mediabox-server). |

For an existing Compose project, start with **Review registration**. This lets you inspect services, ports and storage before starting anything. Keep your project's original name, file order, profiles and environment file. Review elevated permissions and build contexts. The worker has Docker access. A privileged service or Docker socket mount can give an application control of the host.

## Catalog collections

**Custom** starts empty. **Player**, **Automation** and **Family** require an explicit choice of Plex, Jellyfin or Emby. Customizing a media collection keeps that requirement. You can add a second server before removing the first. Monitoring, standalone custom applications and existing Compose projects have no player requirement. The catalog contains 51 service templates, including six compatibility entries hidden from fresh selections. Additional GPU fragments apply only when selected. The manager starts the chosen services and their dependencies.

| Collection | Included applications |
| --- | --- |
| Monitoring | Uptime Kuma and Dozzle. Dozzle reads container logs through the Docker socket. Choose Uptime Kuma alone in Custom if you only need availability checks. |
| Player | One of Jellyfin, Plex or Emby. Use your existing library. |
| Automation | A player, Sonarr, Radarr, Prowlarr and one download client. |
| Family | Automation plus Seerr for household requests. |

Applications outside the catalog, such as a web app with PostgreSQL, can run through **Use Docker Compose**. Each project keeps its own restart policy and configuration. See [backup coverage](RECOVERY.md) before adding persistent data.

## Optional media features

- **Requests and subtitles** — Connect Seerr to the player and library managers. Bazarr needs write access to the TV and movie folders to save subtitles. Review [application connections](INTEGRATIONS.md) before enabling automation.
- **Music, audio and books** — Navidrome reads the music library. Audiobookshelf reads audiobooks and can save podcast episodes. Komga reads books. Check [media paths](STORAGE.md) when adding these services.
- **Transcoding and channels** — Tdarr can process files in place. Test with copies first. Tunarr can create channels from an existing library. Check [hardware acceleration](HARDWARE.md) for the optional Plex and Jellyfin settings.
- **Downloads** — Configure provider access separately. The Deluge VPN and qBittorrent VPN templates require [PIA setup](ovpn/README.md). Keep queues paused while changing paths or testing a VPN.
- **Maintenance** — Review deletion policies before enabling Maintainerr or Cleanuparr. Use either Homer or Dashy on port 80 if you need an additional dashboard.

## Administration and private data

Local administrative interfaces bind to `127.0.0.1`. Access them on the host or through a trusted tunnel. Portainer uses HTTPS on 9443 and SQLite Browser uses HTTPS on 3000. The SQLite username is `mediabox`. Work on database copies under `sqlitebrowser/copies`. File Browser sees `filebrowser/shared`. These paths are relative to the selected catalog stack.

Duplicati has a settings encryption key and separate login. Stage files under `duplicati/sources` and use an independent backup destination. Its local destination is `duplicati/backups`. Speedtest Tracker uses a separate `speedtest/current` directory. Keep earlier history and keys until you verify migration.

Portainer, Dozzle, Watchtower, Netdata and Glances can access the Docker daemon, even with a read-only socket mount. Watchtower defaults to reporting. Use the manager to update catalog images so the recorded digests stay current.

## Compatibility entries

CouchPotato, Headphones, SickChill, Overseerr, Jellyseerr and MinIO are hidden from fresh selections. Existing users can evaluate Radarr, Lidarr and Sonarr as replacements for their older library managers. The importer maps Overseerr or Jellyseerr to Seerr and requires one unambiguous source database. MinIO objects require independent export and transfer to a chosen destination. Keep the old installation intact until you verify your data.
