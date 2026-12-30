# Verify the Docker manager

Five workflows check `web-manager` and `main`. The individual app workflow runs automatically for changes affecting the catalog. Use **Actions → Run workflow** to repeat a suite for a particular branch. Check results for the exact commit you plan to install.

## What runs

| Workflow | Coverage |
| --- | --- |
| [Project checks](.github/workflows/checks.yml) | Shell syntax, Python unit tests, registry manifests, native Compose rendering and three real catalog deployments over HTTPS. The five-service test checks download paths and repeated connection setup. The six-service test exercises Plex and Seerr. |
| [Individual app checks](.github/workflows/catalog.yml) | One Ubuntu runner per catalog selection. The full suite has 65 public selections. It exercises startup, diagnostics, restart, backup and restore for 61 entries and isolated network checks for four credential-dependent tools. Template-only changes can run a subset. Manual dispatch runs the full catalog. |
| [Web manager](.github/workflows/web.yml) | The HTTPS API, phone and desktop browser flows, original Mediabox import, independent stacks, catalog storage layouts and a clean Ubuntu 24.04 virtual machine. |
| [Guided stacks](.github/workflows/guided.yml) | One fresh installation per new guide, including the Office and Immich options, companion services and storage checks. |
| [Manager release rehearsal](.github/workflows/release.yml) | Standalone installation, manager replacement and rollback, blocked update recovery, storage copies, retiring access and a two-machine recovery test. |

Each of the 65 catalog selections starts on a separate Ubuntu 24.04 VM without Docker. The installer provisions Docker and Compose, then builds the manager from the exact commit being tested. Of these selections, 61 use the real manager to deploy, restart, back up and restore. SQL checks modify and recover a row in Immich, Paperless-ngx and Tracearr. Gluetun and Tailscale use disposable settings. Deluge VPN and qBittorrent VPN check that the installer refuses missing credentials and that client interfaces start in isolation. The VM checks isolated startup behavior without authenticating to remote services. Only a user's live accounts and drives can confirm provider access, remote HTTPS and physical SMART readings.

The web workflow tests several boundaries that matter for existing installations.

- **Stacks** registers an Nginx and PostgreSQL project using an override file, environment file, profile, file bind and named volume. It runs alongside Uptime Kuma and a separate imported Jellyfin stack. The test checks stale-plan rejection, per-service controls, updates, configuration recovery, preservation of source files, and that other stacks keep running.
- **Migration** selects a subset of a stopped installation with nested and external media. It checks original file contents, withheld credentials, a stale review, manual export notices, folder permissions and removal of the old settings mount.
- **Browser and API** cover pairing, guided setup and media templates that start with player selection, optional add-ons, monitoring without a player, multiple media servers, conditional download client selection, a simulated port collision, release recommendations, app links, administrator controls, access restrictions, advanced Compose registration, folder discovery, updates and recovery.
- **Recovery** backs up a disposable Navidrome stack through Duplicati to an isolated encrypted destination. It restores without the original Duplicati database, rebinds the music folder and address, and checks the saved image lock and persistent data.
- **Guest** checks a real backup timer and boots without Docker, downloads the exact commit's installer, attaches a test disk and provisions Jellyfin. It checks a synthetic video byte for byte and decodes it from another machine. It repeats playback after reboot and after recovering from a deliberately missing disk. It starts an original-style Sonarr project, adds a TV library through its API and verifies that the manager refuses an import while the source is running. After stopping Sonarr it imports that database into a second stack, checks the instance name, API key and saved TV root, and compares the original files byte for byte. It then stops the copy, restarts the original project, verifies its library and switches back to the imported stack. No personal data is used.

## Recover between two fresh Ubuntu installations

The release workflow starts a clean source VM with two independent ext4 filesystems in a mergerfs pool. It deploys Navidrome and Duplicati, checks the contents of both library branches and publishes a verified snapshot. Duplicati encrypts the copy for transfer. The VM shuts down before a second machine starts. The runner passes along the encrypted volumes and an image inventory checksum. It provides a disposable passphrase separately and discards all three after the test.

The second VM has a fresh manager, different mount points and independently recreated media. It restores without the original Duplicati database and submits the folder mapping through the recovery API. The test checks the restored files and image digests, reads both branches through the running app and verifies startup is blocked when a member disappears. These virtual disks cannot provide physical SMART readings.

## Run local checks

From a clean checkout on Ubuntu 24.04 with Python 3, OpenSSL and loopback networking, run the following commands. They use temporary fixtures and do not start application containers.

```bash
bash -n install.sh
bash -n tests/web_fresh.sh
python3 -m unittest discover -s tests -v
python3 -m unittest ovpn.test_check -v
```

Use disposable hosted runners for the installation suites. They create containers, start services and change test data. Keep personal credentials and real databases out of test fixtures.

Plex tests cover all three image tags, Compose rendering, switching release channels, a running server's identity and rejection of invalid claim codes. Tests simulate account linking. Complete a real claim and verify the version on a subscribed test account separately. The Ubuntu guest also imports a populated copy of a stopped Jellyfin server, checking server, user and movie identifiers, watch history, original files and streamed bytes. The Sonarr test includes a saved tag.

## Private Plex Pass test

The Ubuntu family stack starts and restarts the real Beta image without a personal account. It checks the private helper’s HTTPS login and server identity. The separate timing test uses a loopback stand-in for Plex with 24- and 91-second replies. It verifies a single submission even if the reply arrives after the 90-second deadline.

For a real claim, use a disposable private Ubuntu VM with a private LAN address. Install this checkout, pair Mediabox and select **Plex Pass · Beta** on a new, unclaimed Plex server. Leave it unclaimed in the browser. On the VM, run the following from this checkout as the user who installed Mediabox.

```bash
python3 -I tests/plex_private.py --live
```

The defaults are `~/mediabox-web` and `my-stack`. Add `--manager /absolute/path --stack name` if needed. Enter the Mediabox administrator password at the hidden prompt. Wait for the correct stack and server version before requesting a fresh code at [plex.tv/claim](https://www.plex.tv/claim). Paste it into the hidden local prompt only. This links the VM to the signed-in Plex account. The helper refuses already linked servers and automated input.

After confirmation, type `restart` to check for Plex Pass releases or press Enter to skip. A restart interrupts playback. Verify the owner and subscription features in Plex. An unchanged version can mean the same build is available on both channels. Remove the disposable server from your account when finished.

## Sustained operation

See [field testing](FIELD-TESTING.md) for the local hardware and migration checks and a monitor that includes the manager and player endpoints.

On a dedicated test server, start the apps and confirm their health. Choose a period without planned restarts or scheduled backup pauses. From the reviewed checkout, run the following as an operator with local Docker access. Substitute the test stack names.

```bash
python3 tests/soak.py my-stack office > soak.jsonl
```

The default is 72 hours with one sample per minute. The monitor checks the manager and selected projects for missing, unhealthy, stopped, replaced or restarted containers. It exits with an error if Docker becomes unavailable or there is a large observation gap. Keep the final line showing completion with the tested revision. Test timed backups separately because they intentionally pause apps. A short CI exercise validates the monitor only.

## Before moving live data

1. Restore an independent backup to a test location. Verify ownership, databases, service identities and the original project's ability to start alone.
2. For an existing Compose stack, check the actual file order, profiles, build contexts, network exposure and storage. Verify a database restore independently of [configuration snapshots](RECOVERY.md).
3. For imported media, verify library names, watch history, playback, requests, queues and permissions. Check your actual disks, pool members and any GPU on the destination host.
4. Test commercial accounts and VPN egress separately with transfers paused. A healthy process or HTTP response cannot confirm a working subscription, a live tunnel or all features behind sign-in.
