# Choosing applications

Reviewed 29 December 2026. There are 51 selectable services, plus optional VA-API and NVIDIA overrides for both Plex and Jellyfin. Each module is a separate Compose fragment. Catalog size has no effect on how many containers start. A player alone is sufficient for an existing collection. Add automation only for media you intend to manage. No dashboard, updater or monitoring daemon is required.

## Optional features

| Need | Module and documentation | Decision |
| --- | --- | --- |
| Household requests | [Seerr](https://docs.seerr.dev/getting-started/docker/) | Included in Family. Handles Plex, Jellyfin and Emby. Back up old request databases and follow the [migration guidance](https://docs.seerr.dev/migration-guide/). The module sets the supported user override to match the installer account. This account must be able to write the copied configuration. Never merge two databases automatically. |
| Subtitles | [Bazarr](https://docs.linuxserver.io/images/docker-bazarr/) | Optional. Enter the Sonarr and Radarr details in Bazarr. It needs write access to TV and movie folders to save subtitles. |
| Music | [Navidrome](https://navidrome.org/docs/installation/docker/) | Optional dedicated music player. Reuses the read-only music library. Skip if the main player already serves your music. |
| Audiobooks and podcasts | [Audiobookshelf](https://audiobookshelf.org/docs/documentation/install/docker/) | Reads `MISCDIR/audiobooks`, writes new podcast episodes under `MISCDIR/podcasts`. Keep the app database on local storage. |
| Comics, manga and ebooks | [Komga](https://komga.org/docs/installation/docker/) | Select `/data` in the app for read-only access to `MISCDIR/books`. Allow time and memory for initial indexing. |
| Scheduled TV from a personal library | [Tunarr](https://tunarr.com/getting-started/run/) | Connect your existing player from Tunarr. Transcoding can be expensive. Its UI uses port 8000, previously used by an optional Portainer agent endpoint. |
| Household invitations | [Wizarr](https://docs.wizarr.dev/getting-started/installation) | Optional guided invitations. Built-in authentication stays enabled. Keep invitations on trusted networks unless secure remote access is separately configured. |
| Queue maintenance | [Cleanuparr](https://github.com/Cleanuparr/Cleanuparr) | Administrative, localhost only. Review each policy before enabling cleanup. It can act through service APIs and has no direct library bind. |

## Choosing players, downloaders and tools

- Use [Prowlarr stable](https://docs.linuxserver.io/images/docker-prowlarr/). Before replacing a development build, confirm schema compatibility with a backup. Keep Jackett or NZBHydra2 only when you need another indexer workflow.
- Use `/data/completed` and `/data/incomplete` for separate folders or `/data/downloads/completed` and `/data/downloads/incomplete` for [optimized imports](STORAGE.md#optimized-imports). SABnzbd and NZBGet also retain the original `/downloads` alias. Update old completion settings and verify the *reported* path matches the one in Sonarr, Radarr and Lidarr. Existing queues can require an application-side path mapping.
- See [VPN setup](ovpn/README.md) for the two Binhex clients. The old Deluge service key `arch-delugevpn` is now `delugevpn`. Configure daemon access in Deluge only if required. Privoxy and host peer ports remain off by default. For users who need the optional Deluge proxy, enable it in the service environment and publish its 8118 port only to an authorized interface.
- Players mount libraries read-only by default. Allow edits explicitly in a local module only when writing sidecar metadata or deleting media from a player is required. Plex’s [authorization exception](https://github.com/plexinc/pms-docker#parameters) is omitted. Check existing server settings separately. Intel and AMD require a matching render device. NVIDIA requires the container toolkit. See [hardware diagnostics](HARDWARE.md). Verify hardware playback before depending on it.
- [Uptime Kuma](https://github.com/louislam/uptime-kuma/security/policy) uses its supported v2 line. Back up v1 data first. [Maintainerr](https://docs.maintainerr.info/3.31.0/installation/) uses the project image. Review all deletion rules first. [Requestrr](https://github.com/thomst08/requestrr) uses the active fork and mounts the existing host directory at `/root/config`. Verify application settings after migration.
- [Homer](https://github.com/homer-dashboard/homer) and Dashy are alternatives on port 80. Neither dashboard needs private settings or the Docker socket. Keep indexer helper services internal to Compose or local to the host.
- Legacy options preserve access to older stacks. [CouchPotato](https://docs.linuxserver.io/deprecated_images/docker-couchpotato/), [Headphones](https://info.linuxserver.io/issues/2023-10-17-headphones/), [SickChill](https://docs.linuxserver.io/deprecated_images/docker-sickchill/) and [Overseerr](https://info.linuxserver.io/issues/2026-02-16-overseerr/) use historic tags. Registry availability and compatibility may vary. Prefer Radarr, Lidarr, Sonarr and Seerr respectively. Jellyseerr users can migrate to Seerr. Retire [MinIO](https://github.com/minio/minio) after exporting existing object data. The retired public image returned HTTP 401 during testing. The optional minio service now explicitly selects [PGSTY Silo](https://github.com/pgsty/silo), an independent S3-compatible fork, in a new directory (minio/silo-objects). Only enable this if you accept that change. Export and reimport objects separately. Existing objects are never automatically converted. Never point it at the project root or move a live database manually.

## Optional administration

Local administrative interfaces bind to 127.0.0.1. Access them on the host or through a trusted tunnel. Use HTTPS on ports 9443 for Portainer and 3000 for [SQLite Browser](https://docs.linuxserver.io/images/docker-sqlitebrowser/). The SQLite username is `mediabox`. Work on copies under `sqlitebrowser/copies`. File Browser sees only `filebrowser/shared`. Set unique access credentials before use.

[Duplicati](https://docs.linuxserver.io/images/docker-duplicati/) uses a settings encryption key and a separate login. Its default read-only source is `duplicati/sources`. Stage files explicitly. Its local destination is `duplicati/backups`. Use an independent backup destination and verify restore. Keep the settings key safe. [Speedtest Tracker](https://docs.linuxserver.io/images/docker-speedtest-tracker/) uses a new application key and separate `speedtest/current` directory to protect incompatible data. Review terms before running a speed test.

The [maintained Watchtower fork](https://github.com/nicholas-fedor/watchtower) is optional. It monitors selected, project-labeled services. Its default is report-only, since unmanaged container replacements conflict with Mediabox's saved image digests. Review [scope controls](https://watchtower.nickfedor.com/v1.22.3/getting-started/container-selection/). Prefer Mediabox updates to keep restore records accurate. Portainer, Dozzle, Watchtower, Netdata and Glances can access the Docker daemon. [Treat that as administrator access](https://docs.docker.com/engine/security/), including when a socket mount is read-only. Monitoring capabilities vary with host permissions.

## Other candidates considered

| Candidate | When to reconsider |
| --- | --- |
| [Gluetun](https://github.com/qdm12/gluetun) | Consider when multiple VPN providers or a shared gateway are needed. The five-service design uses a single integrated VPN client and avoids shared-network dependencies. |
| [Recyclarr](https://recyclarr.dev/guide/getting-started/) | Useful for advanced quality profiles. Apply manually after reviewing profiles and saving settings. It changes server configuration independently. |
| [Tracearr](https://docs.tracearr.com/getting-started/installation) | Consider for cross-player analytics. Its extra storage and service requirements are unnecessary for basic playback. Tautulli remains available for Plex. |
| [Dispatcharr](https://github.com/Dispatcharr/Dispatcharr) | Consider separately for authorized live IPTV sources. Tunarr covers creating channels from an existing library. |
| [Immich](https://docs.immich.app/install/requirements/) | Consider a separate deployment for personal photos. Database, machine learning and backup requirements warrant independent sizing. |

This review checks the documented upstream interfaces. It does not certify every registry image, architecture, third-party migration or hardware configuration. Validate chosen services on a disposable host before transferring live data.
