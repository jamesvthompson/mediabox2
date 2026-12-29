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
- **Registry** resolves the default manifest for each module. Alternative Plex tags and platform-specific images still require separate testing. An unavailable image or registry timeout fails this job.

The startup statistics in the logs are snapshots on fresh hosts. They do not measure idle consumption, simultaneous playback or transcoding. No job connects to a personal server. Use a disposable checkout with no personal keys. The lifecycle scripts intentionally refuse to run outside hosted CI.

## Testing one application at a time

Use [Individual app checks](https://github.com/jamesvthompson/mediabox2/actions/workflows/catalog.yml) on the rebuild branch. The workflow can run the entire catalog on separate Ubuntu 24.04 machines. Pushing changes to individual modules selects those modules and any dependent apps. Updating the catalog test itself requests the full matrix. Check the job list for the scope of a particular run.

Each job previews one selection. For the 49 selections without a VPN, the test runs install, checks the published web endpoint or service process, runs status and doctor, restarts, makes a verified backup, restores it and checks availability again. It checks that the recovered settings match. Required passwords are generated inside the disposable job. The tests never submit real household information.

- A successful web check accepts an initial page, redirect or authentication prompt. It cannot validate all controls behind a login. The Plex and Jellyfin preset jobs check specific responses. The Jellyfin playback job also indexes and streams a synthetic clip.
- Tdarr Node includes the required server. Its own image health check must report the worker connected. Watchtower has no web UI. The test checks for the running scheduler.
- The two VPN jobs verify that missing credentials block installation. They exercise the VPN images with no provider profile in an isolated network. An independent client-only test uses a separate container with no external network or published ports to check the local interface before and after restart. The shipped services always require VPN. These jobs cannot verify a tunnel, public exit address, kill switch, live transfers or a provider-authenticated backup.
- The main workflow also checks a fresh host, drives the text menu to a cancelled install and tests a noninteractive preview against an existing library containing spaces and mixed-case folder names.

## Before rolling out to an existing library

1. Keep a separate verified backup and test the restore against a copy of the actual database. Confirm Plex identity, request history, watched state, ownership, media paths and storage UUIDs. Verify the previous stack still starts alone after rollback.
2. Check LAN access on intended devices. Confirm authentication and firewall policy for each exposed application. Inspect dashboard assets for private values. Test a missing drive at boot and after reconnect.
3. Test the selected player from a real client, including subtitles, seeking, direct play and one transcode. Check that hardware acceleration actually engages on the selected GPU. Test a software fallback separately.
4. Complete account sign-in and provider configuration. Verify the VPN egress and fail-closed behavior with no active transfers. Use an authorized sample to verify the chosen downloader, importer, library scan and request workflow.
5. Compare equivalent libraries on the same machine. Let startup scans settle, record 10 minutes of CPU, resident memory and disk I/O, then repeat at equivalent playback load. Include app caches and full snapshot space. Retain rollback data until the results are accepted.
