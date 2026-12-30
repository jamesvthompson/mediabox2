# Test your own server

Use an isolated Ubuntu test machine and the same reviewed checkout you installed. Keep tokens, private backups and raw application logs on the machine.

## Check Plex and stability

1. Claim an unlinked test server using [the Plex Pass steps](README.md#plex-and-plex-pass). After the restart, check the running version in **Plex account** and play a title from another device. A subscribed account is needed to verify access to Plex Pass builds.
2. Wait for all apps to become healthy. Choose a period without scheduled backup pauses or intentional restarts. Keep regular backups on your production server running.
3. In a persistent terminal on the test host, run the command below from the development checkout. Replace `my-stack` with your Compose project name. Use `--player jellyfin` for Jellyfin, or omit the player option to check Docker alone.

```bash
python3 tests/soak.py my-stack --player plex | tee soak.jsonl
```

The default is 72 hours with one sample per minute. For a quick check, add `--seconds 60 --interval 10` before the pipe. The player option also checks the manager's HTTPS certificate and health with the default installation folder. Use `--manager /path/to/installation` for a different location. The last line must show both `complete` and `observed72h` as true for a full run. A gap, restart or lost endpoint stops the check. This verifies availability. Check playback and seeking separately.

## Check a legacy import

Use independent backups of a stopped installation. Follow the [import procedure](README.md#import-an-original-mediabox-server). Keep the original available for rollback. Check the same users, folders, watch history, requests and queues in the imported apps. Confirm playback, seeking and permissions. On an isolated copy, stop the imported stack, verify the original still starts with its own database and stop it before switching back.

For two independent, offline SQLite copies with all journaled writes committed, compare supported records without printing personal data.

```bash
python3 tests/field_checks.py --database /backup/before/sonarr.db /backup/after/sonarr.db
```

Repeat `--database` for more pairs. A match covers only the listed tables and selected columns. A different schema, unsupported database, pending journal or an unreadable file requires manual verification. Never discard journal files to make the check pass.

## Check hardware and networking

Run `python3 tests/field_checks.py` for local device availability. Add `--providers "$HOME/mediabox-web/appdata"` to check for private provider files without reading their contents. A detected device or configuration file alone cannot establish that it works.

- For each GPU you use, run the hardware check in Maintenance and verify a real transcode in the player dashboard. See [hardware](HARDWARE.md).
- Check physical disk identity and SMART readings in Scrutiny. Verify every member of a storage pool.
- Test the VPN with a signed-in provider and verify the downloader's outbound route. Confirm private HTTPS from a second device in your Tailscale network. See [networking](NETWORK.md).
- Keep the test revision and results. Review the [release checklist](RELEASE.md) before moving to the live repository.
