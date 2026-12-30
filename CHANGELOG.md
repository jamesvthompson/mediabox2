# Changelog

## 1.0.0-beta.1 — Unreleased

- Choose Plex Pass in the wizard, link an unclaimed Plex account from the manager and check the running version. Check current image tags before reviewing available updates.
- Server-only apps offer private SSH instructions. Failed tasks show recovery steps. Administrator and household passwords must differ when you set them.
- Added migration checks for watched Jellyfin media and Sonarr tags, offline comparisons, hardware checks and a restart-aware stability monitor.

- New guided stacks cover personal files, ebooks, family recipes and home office documents. [Syncthing, Calibre-Web Automated and Mealie](EXTRAS.md) can run independently. Paperless-ngx can add Apache Tika and Gotenberg together for Office files and email.
- The dashboard provides setup tasks, backup settings, playback checks, health notices and checks for available updates. Media stacks require a player choice and support multiple players. Other stacks remain independent.
- [Scheduled backups and recovery](BACKUPS.md) cover backup policies, verification and optional handoff to Duplicati. Keep a separate backup of media files.
- Manager maintenance adds locally staged updates, health checks, automatic recovery on failed replacement and an offline rollback command. Existing installations can upgrade in place. See [the release guide](RELEASE.md).
- Storage tools identify which catalog stacks use approved locations, verify offline media copies and guard against removing approvals still in use.
- Legacy imports recheck the stopped project and storage before accepting the copy. In-place restores check image availability, disk space and ports, then verify the replacement files before pausing apps.
- The fresh Ubuntu release rehearsal exercises failed updates and storage changes alongside the existing legacy import, playback and reboot checks.
