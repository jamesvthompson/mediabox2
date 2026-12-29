# Verification for the Docker web manager

[Web manager runs](https://github.com/jamesvthompson/mediabox2/actions/workflows/web.yml?query=branch%3Aweb-manager) build both local images. Each job uses a fresh GitHub-hosted Ubuntu runner.

- **Storage** renders the 51 selections and multi-app combinations through Compose and checks binds, access modes and directory creation.
- **API** checks the two containers, pairing, stale drafts and plans, folder restrictions, installation, independent addition without restarting the player, scoped updates, retained data, backups and restore.
- **Browser** uses Chrome with the installer certificate pinned. It exercises a phone-sized touch viewport and a desktop viewport, first sign-in, folder permissions, Jellyfin setup, storage refresh during editing, controls, household restrictions and restore.
- **Migration** imports a synthetic stopped legacy server with both a nested `content` folder and an external library. It checks the live worker mounts before and after detaching the old server and verifies the original files, saved approvals, pairing and paused state after reinstalling.
- **Guest** boots an independent Ubuntu 24.04 image without Docker. It downloads this commit’s installer, mounts a test disk, runs Jellyfin through HTTPS setup, plays a video, reboots with and without storage and verifies playback after recovery.

[Individual app checks](https://github.com/jamesvthompson/mediabox2/actions/workflows/catalog.yml?query=branch%3Aweb-manager) run each selection on a separate host through the Docker manager. The VPN cases validate refusal without credentials, isolation and client startup without using a real subscription. The full catalog runs on manual dispatch and changes to the main catalog test, worker, engine or storage implementation. Module-only pushes can target a subset.

Allow for registry throttling, network failures and startup timeouts. Review the job logs for each failed test before treating a build as verified. Check actual hardware encoding, VPN egress, commercial accounts, mergerfs hardware and existing databases on a separate test host before cutover.

## Reproduce the checks

The [web workflow](.github/workflows/web.yml) runs on the `web-manager` branch. The guest test downloads the exact commit from the current run, installs Docker with consent in a disposable Ubuntu VM and attaches a separate disk. The guest checks the stream byte for byte. An external client reads part of the file and decodes all 50 frames. The test repeats playback after reboot, verifies safe startup refusal when the disk is absent and plays the sample again after recovery.

The [app workflow](.github/workflows/catalog.yml) uses separate disposable hosts. The 49 non-VPN jobs exercise the HTTPS manager, including real installs, readiness, diagnostics, restart, backup and restore. A web response or a healthy process does not establish that every feature behind a login works. The two VPN jobs run offline. Never add personal keys or provider credentials to test fixtures.

The [core workflow](.github/workflows/rebuild.yml) also runs unit tests, registry checks, Compose validation and terminal regression tests for shared code. The Standard and Family jobs exercise multi-app setup, download paths, app connections and software encoding. The terminal test tools stay outside the installed web manager.

On an Ubuntu 24.04 development machine with a clean checkout, you can run the unit tests without starting the media stack.

```bash
for f in *.sh; do bash -n "$f" || exit 1; done
python3 -m unittest discover -s tests -v
python3 -m unittest ovpn.test_check -v
```

Use hosted runners for Docker lifecycle tests. They create and remove test containers and data. No workflow needs access to your media server.

## Before rolling out to an existing library

1. Keep a separate verified backup and test the restore against a copy of the actual database. Confirm Plex identity, request history, watched state, ownership, media paths and storage UUIDs. Verify the previous stack still starts alone after rollback.
2. Check LAN access on intended devices. Confirm authentication and firewall policy for each exposed application. Inspect dashboard assets for private values. Test a missing drive at boot and after reconnect.
3. Test the selected player from a real client, including subtitles, seeking, direct play and one transcode. Check that hardware acceleration actually engages on the selected GPU. Test a software fallback separately.
4. Complete account sign-in and provider configuration. Verify the VPN egress and fail-closed behavior with no active transfers. Use an authorized sample to verify the chosen downloader, importer, library scan and request workflow.
5. Compare equivalent libraries on the same machine. Let startup scans settle, record 10 minutes of CPU, resident memory and disk I/O, then repeat at equivalent playback load. Include app caches and full snapshot space. Retain rollback data until the results are accepted.
