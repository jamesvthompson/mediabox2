# Scheduled backups and replacement servers

Each **catalog stack** has its own backup schedule, including stacks imported from the original Mediabox. For custom Docker Compose projects or an in-place restore, see [Recovery](RECOVERY.md).

## Schedule a verified backup

1. Open **Settings → Maintenance → Backups → Backup settings**. Choose daily or weekly and a UTC time when the apps can pause. Weekly backups run on Sunday. The schedule starts off.
2. Save the settings and run a manual backup now. Check task history and verify that your apps resume. Apps you had stopped stay stopped.
3. Check free space and automatic retention. Scheduled backups and deployment rollback copies share the stack's retention limit. Three is the default. Zero keeps them all. Manual backups stay until you remove them yourself.

The worker checks for due backups every 30 seconds. It waits for active tasks and catches up once after downtime. A failed scheduled job leaves an error in the backup settings and waits for the next scheduled slot. Fix the issue and run a manual backup to check the result.

Snapshots include selected app directories, internal databases, private settings, mount records and image digests. Keep media, download queues, external databases, manager accounts and the matching software revision separately. Preserve any images you may need if the registry becomes unavailable.

## Keep an encrypted copy elsewhere

**Sharing a snapshot gives Duplicati read access to app files, credentials and network identities.** Enable this only for a trusted Duplicati installation. Local copies are plaintext.

1. Add Duplicati to the stack you want to protect. Each stack has its own export. If another stack already uses port 8200, the review shows a different server-only port. If upgrading an older installation, deploy the updated module so Duplicati sees the new read-only mount.
2. Enable sharing in Backups and run a manual backup. The manager publishes a verified copy under `/mediabox/latest` inside Duplicati. Allow space for the local backup and a separate export while the previous export is still present.
3. In Duplicati, create a backup job with **AES encryption**. Store the independent encryption passphrase and recovery details outside the server. Choose a destination on another machine or in remote storage. Use `/mediabox/latest/` as the source, including hidden files, metadata and empty directories.
4. Schedule that job after the local backup normally finishes. Leave enough time to avoid overlapping jobs. Run it once and verify a restore into a separate folder. The manager reports local publication only. Check remote completion and retention in Duplicati.

Only completed manual and scheduled backups replace the shared copy. Disabling sharing removes that copy. Local snapshots and existing remote backups remain separate. Avoid using the container's local `/backups` directory for this job because it lives inside Duplicati's own app data.

## Recover on a replacement Ubuntu server

1. Take the original server offline. Use the same numeric Linux user and group. Install the manager with the replacement LAN address and approve the new storage roots. Reconnect or restore all external libraries and download queues first.
2. Restore the trusted backup to a private staging directory using [Duplicati](https://docs.duplicati.com/duplicati-programs/command-line-interface-cli) with Linux permissions preserved (`--restore-permissions=true`). Find `manifest.json`, `data/` and `snapshot-id.txt` together. A local manager snapshot already uses the correct directory name.
3. Place the entire restored directory in the **empty** stack's `backups/` folder. Name it using the original ID in `snapshot-id.txt`. The default location for `my-stack` is `~/mediabox-web/appdata/backups/<id>/`. For a named stack use `~/mediabox-web/appdata/projects/<name>/backups/<id>/`. Keep the directory private and ensure the files retain their original permissions. Leave the manifest unchanged.
4. Open the same stack name in setup. Expand **Restore from a backup** and choose **Review recovery**. Review the recorded apps and IP. Map each old location to the existing folder on the replacement host. Optimized imports require the original folder names. Confirm only after checking that these are the intended disks and the old server is offline.
5. The manager verifies the file inventory and owners, checks ports, storage and locked images, then copies into an empty stack. It starts the restored apps with the new host settings. If startup fails after copying, keep the restored data and inspect the failed job before retrying startup.
6. Verify logins, libraries, database health, network identities and any app-specific URLs. Review Duplicati's own schedules before resuming remote jobs. Re-enable hardware acceleration, disk monitoring, household access and manager backup schedules as needed.

The integrity checks detect damaged files. They cannot establish who created the snapshot. Restore only trusted copies and keep any server with the same Tailscale or other application identity offline.
