# Backups and recovery

Sign in as the administrator and open **Maintenance**. Plan for a playback and transfer interruption during backup or restore. The web menu stays available.

## Before making a change

1. Under **Backups**, choose **Check backup space**. The next copy must fit before any older automatic copies can be removed.
2. Select **Create backup** and confirm. Mediabox pauses running apps, copies and verifies their data, then restarts those apps.
3. Open **Task history**. Wait for **Complete**, record the backup name and check that playback resumed.

The default backup folder is `~/mediabox-web/appdata/backups`. A snapshot includes selected app directories, private settings, mount records, image digests and checksums. It can contain passwords and large app caches. **Keep snapshots private. They are unencrypted.**

Keep independent backups of media, downloads, external databases and the full manager directory, including web accounts and TLS keys. Preserve ownership, permissions and symbolic links. Exclude the live IPC socket. Save the matching software revision and retain working Docker images where possible. An image digest identifies an image but cannot recreate it if it disappears from the registry.

Under **Settings → Automatic backups**, the default is three. Set **Backups to keep** to 1–100 or use 0 to keep all. Cleanup runs after a successful change that creates an automatic backup. It only removes verified copies tracked by Mediabox. Manual backups stay until you remove them.

## Restore a local backup

1. Use the original server, Linux account, LAN address and [storage mounts](STORAGE.md). Leave space for a backup of the current apps and a working copy of the selected snapshot.
2. In **Maintenance → Backups**, select **Restore** beside the trusted copy. Check the name and confirm **Restore backup**. If setup opens with local backups available, use **Recover an existing server**.
3. Restore replaces saved settings and app data and starts the saved applications, including previously stopped apps. Check playback, libraries, downloads, app connections and household sharing. Changes to media files require separate recovery.

Mediabox keeps replaced data in a private `appdata/.recovery-*` directory. Keep it until you verify the restored server. If restoration is interrupted, leave the apps stopped and preserve both sets of files. Never edit the checksum inventory to force a restore.

## Move from the original Mediabox

Stop the original project and any other database writers. Back up the original settings, apps and media independently. The importer expects one Compose file, a regular `.env` and separate app directories. Review custom mounts separately. Preserve original encryption keys, export MinIO objects separately and reconcile duplicate Overseerr and Jellyseerr databases before moving to Seerr.

Follow the [import instructions](README.md#import-an-original-mediabox-server). Choose **Import an existing Mediabox server** in setup. Select **Review import** and check paths, write access, ports and credentials before choosing **Import server**. The worker copies supported app data and leaves media in place. It refuses to overwrite existing app folders. Preserve any partial copy if import fails.

Check user accounts, watch history, playback, requests, queues and VPN routing before resuming downloads. Detach the old settings once verified. Keep the old project directory if its `content` folder still holds media.

**To switch back**, select **Maintenance → Stop all**. Verify that every media app has stopped in **Applications** before starting the original project. Never run both servers against the same writable library. Changes made to shared media since migration remain in place.

## If a check fails

- **Ownership** — Compare `id` with `stat` on the reported file. The copier rejects files owned by another user or group. Use the app’s export process or an ownership-preserving administrator backup. Avoid recursive ownership changes across apps or media.
- **Missing disk** — Restore the original mount. Rerun the installer with the same options if the worker still sees the old mount. Use **Maintenance → Check storage** before restarting apps.
- **Lost login** — Rerun the installer with `--repair-code` from the original account and installation directory. This resets both manager logins and issues a new pairing code. App accounts stay intact.
- **Unavailable menu** — Check both management containers with the commands below. Adjust the directory for custom installs. Treat logs as private.

```bash
sudo docker compose -p mediabox-management -f "$HOME/mediabox-web/compose.yaml" ps
sudo docker compose -p mediabox-management -f "$HOME/mediabox-web/compose.yaml" logs --tail 50
```
