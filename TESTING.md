# Validation and release criteria

[Branch runs](https://github.com/jamesvthompson/mediabox2/actions?query=branch%3Arebuild) record the exact checkout and outcome. Inspect all jobs on the same commit. A catalog check says nothing about the availability of personal accounts, the security of an application or the suitability of your media hardware.

## Local checks

From a clean checkout, run the following with no credentials and no live media attached.

```bash
for f in *.sh; do bash -n "$f" || exit 1; done
python3 -m unittest discover -s tests -v
python3 -m unittest ovpn.test_check -v
```

The tests use temporary fixtures and injected failures for service resolution, cancellation, private settings, mount identity, missing or mismatched modules, failed start/pull/down, manifest verification, migration, partial restore, dashboards, application APIs and VPN configuration. The VPN parser tests use synthetic files. Registry checks require Docker Buildx and make requests for public image manifests.

## Disposable Ubuntu 24.04 jobs

- **Ubuntu** validates the catalog and preset matrix with native Compose. It installs Jellyfin in a temporary checkout, verifies the published information endpoint, serves a synthetic silent test clip via the local API and checks the media mount. It applies and removes Homer, performs a backup, update, start, stop and restore, and checks that reset preserves the sample file.
- **Standard** starts Jellyfin, Sonarr, Radarr, Prowlarr and SABnzbd. It verifies the same completed file from three containers, exercises the API integrations twice, then checks a local backup.
- **Family** starts Plex and Seerr with the same four automation services, checks first-run availability and takes a backup. It does not use a Plex account.
- **Migration** checks a separate synthetic installation with local media paths, copies a settings marker into a fresh Jellyfin installation and checks both the original and new paths.
- **Registry** resolves the default manifest for each module. Alternative Plex tags, platform-specific images and all optional apps still require individual runtime testing. An unavailable image or registry timeout fails this job.

The startup statistics in the logs are snapshots on fresh hosts. They do not measure idle consumption, simultaneous playback or transcoding. No job connects to a personal server. Use a disposable checkout with no personal keys. The lifecycle scripts intentionally refuse to run outside hosted CI.

## Before rolling out to an existing library

1. Keep a separate verified backup and test the restore against a copy of the actual database. Confirm Plex identity, request history, watched state, ownership, media paths and storage UUIDs. Verify the previous stack still starts alone after rollback.
2. Check LAN access on intended devices. Confirm authentication and firewall policy for each exposed application. Inspect dashboard assets for private values. Test a missing drive at boot and after reconnect.
3. Test the selected player from a real client, including subtitles, seeking, direct play and one transcode. Check that hardware acceleration actually engages on the selected GPU. Test a software fallback separately.
4. Complete account sign-in and provider configuration. Verify the VPN egress and fail-closed behavior with no active transfers. Use an authorized sample to verify the chosen downloader, importer, library scan and request workflow.
5. Compare equivalent libraries on the same machine. Let startup scans settle, record 10 minutes of CPU, resident memory and disk I/O, then repeat at equivalent playback load. Include app caches and full snapshot space. Retain rollback data until the results are accepted.
