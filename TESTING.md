# Verification for the Docker web manager

[Web manager runs](https://github.com/jamesvthompson/mediabox2/actions/workflows/web.yml?query=branch%3Aweb-manager) build both local images. Each job uses a fresh GitHub-hosted Ubuntu runner.

- **Storage** renders the 51 selections and multi-app combinations through Compose and checks binds, access modes and directory creation.
- **API** checks the two containers, pairing, stale drafts and plans, folder restrictions, installation, independent addition without restarting the player, scoped updates, retained data, backups and restore.
- **Browser** uses Chrome with the installer certificate pinned. It exercises a phone-sized touch viewport and a desktop viewport, first sign-in, folder permissions, Jellyfin setup, storage refresh during editing, controls, household restrictions and restore.
- **Migration** imports a synthetic stopped legacy server with both a nested `content` folder and an external library. It checks the live worker mounts before and after detaching the old server and verifies the original files, saved approvals, pairing and paused state after reinstalling.
- **Guest** boots an independent Ubuntu 24.04 image without Docker. It downloads this commit’s installer, mounts a test disk, runs Jellyfin through HTTPS setup, plays a video, reboots with and without storage and verifies playback after recovery.

[Individual app checks](https://github.com/jamesvthompson/mediabox2/actions/workflows/catalog.yml?query=branch%3Aweb-manager) run each selection on a separate host through the Docker manager. The VPN cases validate refusal without credentials, isolation and client startup without using a real subscription. The full catalog runs on manual dispatch and changes to the main catalog test, worker, engine or storage implementation. Module-only pushes can target a subset.

Allow for registry throttling, network failures and startup timeouts. Review the job logs for each failed test before treating a build as verified. Check actual hardware encoding, VPN egress, commercial accounts, mergerfs hardware and existing databases on a separate test host before cutover.

## Earlier rebuild verification

[Branch runs](https://github.com/jamesvthompson/mediabox2/actions?query=branch%3Arebuild) record the exact checkout and outcome. Inspect all jobs on the same commit. A catalog check says nothing about the availability of personal accounts, the security of an application or the suitability of your media hardware.

## Local checks

From a clean checkout, run the following with no credentials and no live media attached.

```bash
for f in *.sh; do bash -n "$f" || exit 1; done
python3 -m unittest discover -s tests -v
python3 -m unittest ovpn.test_check -v
```

The tests use temporary fixtures and injected failures for service resolution, cancellation, private settings, mount identity, missing or mismatched modules, failed start/pull/down, manifest verification, migration, partial restore, dashboards, application APIs and VPN configuration. The VPN parser tests use synthetic files. Registry checks require Docker Buildx and make requests for public image manifests.

## From a clean Ubuntu server to playback

[Fresh Ubuntu install](https://github.com/jamesvthompson/mediabox2/actions/workflows/fresh.yml) boots an independent Ubuntu 24.04 amd64 guest from a signed, checksum-verified cloud image. It starts without Docker. The runner attaches a temporary second disk with existing Movies, TVShows and MP3 folders. The test account has passwordless sudo only in this throwaway VM. The installer still requires explicit consent for host changes.

1. Fetch the bootstrap at the tested commit, use the text menus to approve package installation and select Essential, Jellyfin and the media drive. Rerun the installer and check that configuration stays intact.
2. Drive the account wizard through a terminal with a generated password. Add a movie library with local metadata, index a two-second synthetic silent video and compare the streamed bytes with the source.
3. Check storage, the software encoder, benchmark, backup and diagnostics. From outside the guest, sign in through a loopback-only forwarded port, verify a partial read and decode the entire video.
4. Reboot the guest and verify a new boot ID, the mounted disk, the original file, the account and playback. The test password lives briefly in a private guest file, outside the backup inventory. The test removes it at the second login and destroys the VM.

## Disposable Ubuntu 24.04 jobs

- **Ubuntu** validates all 51 apps and 81 preset and encoder combinations with native Compose. It installs Jellyfin in a temporary checkout, verifies the published information endpoint, serves a synthetic silent test clip via the local API and checks the media mount. It applies and removes Homer, checks automatic retention with a protected manual copy, update, start, stop and restore, and checks that reset preserves the sample file.
- **Standard** starts Jellyfin, Sonarr, Radarr, Prowlarr and SABnzbd. It verifies the same completed file from three containers, exercises the API integrations twice, then checks a local backup.
- **Family** starts Plex and Seerr with the same four automation services, checks first-run availability, encodes a silent MJPEG sample with the bundled Plex transcoder and takes a backup. It does not use a Plex account.
- **Migration** checks a separate synthetic installation with local media paths, copies a settings marker into a fresh Jellyfin installation and checks both the original and new paths.
- **Registry** resolves the default manifest for each module. Alternative Plex tags and platform-specific images still require separate testing. An unavailable image or registry timeout fails this job.

The startup statistics in the logs are snapshots on fresh hosts. They do not measure idle consumption, simultaneous playback or transcoding. No job connects to a personal server. Use a disposable checkout with no personal keys. The lifecycle scripts intentionally refuse to run outside hosted CI.

## Testing one application at a time

Use [Individual app checks](https://github.com/jamesvthompson/mediabox2/actions/workflows/catalog.yml) on the rebuild branch. The workflow can run the entire catalog on separate Ubuntu 24.04 machines. Pushing changes to individual modules selects those modules and any dependent apps. Updating the catalog test itself requests the full matrix. Check the job list for the scope of a particular run.

Each job previews one selection. For the 49 selections without a VPN, the test runs install, checks the published web endpoint or service process, checks the setup guide, startup benchmark, backup forecast, status and doctor, restarts, makes a verified backup, checks advertised container health after resuming, restores it and checks availability again. It checks that the recovered settings match. Required passwords are generated inside the disposable job. The tests never submit real household information.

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
