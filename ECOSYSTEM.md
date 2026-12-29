# Compare stacks and apps

Choose **Guide me → Watch movies and TV** to build a media stack, or **Browse stacks** to start with one of the options below. Both media paths start with your choice of players. Use **Help me choose** to compare Plex, Jellyfin and Emby. You can run more than one.

| Choose | When you want to… | Suggested setup |
| --- | --- | --- |
| **Stream your library** | Play movies and shows you already own. | Any combination of Plex, Jellyfin and Emby. |
| **Automated library** | Download and organize new movies and shows. | Your players, Sonarr for shows, Radarr for movies, Prowlarr for search sources and a download client. |
| **Family requests** | Let household members request shows and movies. | Automated library plus Seerr for requests. |
| **Complete media** | Handle requests, add subtitles and check service availability. | Family requests plus Bazarr for subtitles and Uptime Kuma for monitoring. |
| **Server monitoring** | Check whether services are reachable and inspect container logs. | Uptime Kuma and Dozzle. Dozzle needs Docker socket access. |
| **Pick individual apps** | Build your own stack or run a single tool. | An empty selection. The manager includes dependencies for the apps you choose. |

The first four stacks require at least one player. Monitoring, individual apps and existing Compose projects work independently.

Open [Advanced stacks](ADVANCED.md) for family photos, a digital filing cabinet, server health, live TV or private remote access. For media projects, choose **Essential** for just the selected players and folders, **Recommended** to pick add-ons, or **Advanced** to see more tools up front.

## Choose add-ons

Every add-on is optional. Media templates preselect suggested features. Clear them all for playback alone, or mix and match.

| Feature | Apps and requirements |
| --- | --- |
| Download and organize movies and shows | Sonarr, Radarr, Prowlarr and a download client. |
| Household requests | Seerr plus the download and organization tools. |
| Subtitles | Bazarr, Sonarr and Radarr. Works with an existing library without a download client. |
| Service alerts | Uptime Kuma checks availability and sends alerts you configure. |
| Music | Navidrome streams your music collection. |
| Audiobooks | Audiobookshelf streams your audiobooks. |
| Watch history | [WatchState](https://github.com/arabcoders/watchstate) appears with multiple players. Match accounts before you sync. |
| Video quality | [Profilarr](https://github.com/Dictionarry-Hub/profilarr) appears with Sonarr or Radarr. Review profiles before you apply them. |

Only the guided download and request features take you to the download client screen. Choose SABnzbd or NZBGet for Usenet, or choose a [PIA VPN](ovpn/README.md) client or [qBittorrent via Gluetun](NETWORK.md) for torrents. No player or client is preselected. If you lack a provider, skip downloads and requests. Review your apps by purpose and use **Customize apps** for individual changes before choosing folders and reviewing the final plan.

After installation, open apps from **Your apps**. Use **Settings → Add apps** to expand a stack later. To replace a media server, add its replacement before removing the last one. The catalog has 56 choices for fresh installs, five compatibility entries and ten internal services managed with their parent applications.

## Mediabox classics

Expand **Mediabox classics** in Add-ons or select that filter in **Customize apps** or **Settings → Add apps**. These individual choices keep their own settings. Use **Import Mediabox** to bring existing data over. The installer flags overlapping roles and shows available release dates.

| Original tool | When to choose it |
| --- | --- |
| [SickChill](https://github.com/SickChill/sickchill/releases) | Keep an existing TV workflow. The project publishes its own image. The [old LinuxServer image](https://github.com/linuxserver/docker-sickchill) is archived. Open port 8081 on the server. Check the copied settings, TV root and queue paths before turning on automation. Give each folder one organizer. |
| [Ombi](https://github.com/Ombi-app/Ombi/releases) | Keep a familiar request portal. Set up its library connections manually. |
| [Requestrr](https://github.com/thomst08/requestrr) | Handle requests in Discord after setting up your own bot. |
| [Jackett](https://github.com/Jackett/Jackett/releases) | Keep existing tracker searches. |
| [NZBHydra2](https://github.com/theotherp/nzbhydra2/releases) | Search several Usenet sources together. |
| [NZBGet](https://docs.linuxserver.io/images/docker-nzbget/) | Use the maintained download client with a Usenet account. |

These are fresh installations unless you use the importer. If you choose individual tools, configure them in their own interfaces. The guided automation feature still uses Sonarr, Radarr and Prowlarr. The guided request feature uses Seerr.

## Conflicts and maintenance

- **Shared features** are optional. Keep multiple media servers or downloaders if you use them. When a pair competes for the same address, port and protocol, select which app to keep. The worker also checks the actual host before installation.
- **Release dates** help compare similar apps. The installer favors the most recent dated option, excludes known retired apps and identifies ties or missing dates. A container image update can reflect packaging changes alone. The review never changes your choices automatically.
- **Support warnings** identify archived projects, deprecated images and replacements. A year without a known release or image update prompts a maintenance check. An old release alone does not establish that support ended.
- **Public lookups** run for selected catalog apps. The worker uses a fixed list of GitHub, Plex and Docker Hub endpoints. Those providers see the server IP and the requested public project or image. No stack name, credentials, paths or media information are sent. Results are cached for a day. Offline, the installer uses labeled saved dates when available.

## Bring an existing project

Choose **Import Mediabox** to copy selected applications from an original [tom472/mediabox](https://github.com/tom472/mediabox) server. Follow the [migration instructions](README.md#import-an-original-mediabox-server). Home replaces Homer and Dashy, so the importer skips both dashboards and leaves their original files untouched.

For an existing Compose project, such as a web app with PostgreSQL, [approve a trusted project folder](README.md#register-a-compose-project) with `--project`. Open **Stacks → Advanced → Use Docker Compose**. Keep the original name, file order, profiles and environment file. Choose **Review registration** to inspect services, ports and mounts before starting anything. Plan distinct host ports and writable storage for each stack.

Review elevated permissions and build contexts. The worker has Docker access. A privileged service or Docker socket mount can give an application control of the host. Each project keeps its own restart policy and configuration. See [backup coverage](RECOVERY.md) before adding persistent data.

## Optional media features

- **Requests and subtitles** — Connect Seerr to the player and library managers. Bazarr needs write access to the TV and movie folders to save subtitles. Review [application connections](INTEGRATIONS.md) before enabling automation.
- **Music, audio and books** — Navidrome reads the music library. Audiobookshelf reads audiobooks and can save podcast episodes. Komga reads books. Check [media paths](STORAGE.md) when adding these services.
- **Transcoding and channels** — Tdarr can process files in place. Test with copies first. Tunarr can create channels from an existing library. Check [hardware acceleration](HARDWARE.md) for the optional Plex and Jellyfin settings.
- **Downloads** — Configure provider access separately. The Deluge VPN and qBittorrent VPN templates require [PIA setup](ovpn/README.md). Keep queues paused while changing paths or testing a VPN.
- **Maintenance** — Review deletion policies before enabling Maintainerr or Cleanuparr.

## Administration and private data

Local administrative interfaces bind to `127.0.0.1`. Access them on the host or through a trusted tunnel. Portainer uses HTTPS on 9443 and SQLite Browser uses HTTPS on 3000. The SQLite username is `mediabox`. Work on database copies under `sqlitebrowser/copies`. Imported File Browser instances see `filebrowser/shared`. These paths are relative to the selected catalog stack.

Duplicati has a settings encryption key and separate login. Stage files under `duplicati/sources` and use an independent backup destination. Its local destination is `duplicati/backups`. Speedtest Tracker uses a separate `speedtest/current` directory. Keep earlier history and keys until you verify migration.

Portainer, Dozzle, Watchtower, Netdata and Glances can access the Docker daemon, even with a read-only socket mount. Watchtower only monitors matching containers. Use **Settings → Update stack** for catalog images pinned by digest.

## Compatibility entries

CouchPotato, Headphones, [File Browser](https://github.com/filebrowser/filebrowser), Overseerr and Jellyseerr are hidden from fresh selections. File Browser is archived and receives no security updates. Existing users can evaluate Radarr, Lidarr and Sonarr as replacements for their older library managers. The importer maps Overseerr or Jellyseerr to Seerr and requires one unambiguous source database. For fresh S3 storage, [Silo](https://github.com/pgsty/silo) is a maintained independent fork. The server-only console uses port 9001 and the username `minio`. The internal module ID stays `minio` for compatibility. Its storage is separate under `minio/silo-objects`. MinIO objects require independent export and transfer to a chosen destination. Keep the old installation intact until you verify your data.
