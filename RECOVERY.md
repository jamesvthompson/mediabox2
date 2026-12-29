# Backups and recovery

Open **Stacks** and check the name and type on the card before choosing a backup. The manager keeps each stack's recovery records separate. **Local backups can contain passwords and API keys in plain text.** Protect the installation directory and keep an independent, encrypted backup on another device.

| Stack type | What the manager saves | What you must back up separately |
| --- | --- | --- |
| App catalog, including imported Mediabox | Selected application directories, private settings, mount records, image digests and a verified file inventory | Media, download queues, external databases, removed applications and manager accounts |
| Docker Compose | The last configuration registered or deployed through the manager, including resolved environment values | Source YAML, environment and secret files, bind contents, named and anonymous volumes, databases, build sources, images and external resources |

Also preserve the full manager directory, normally `~/mediabox-web`, including installation settings, credentials and TLS keys. Exclude the live IPC socket. Use application-aware database exports or stop all writers before copying data. Keep the matching software revision and any images needed for rollback. An image digest alone cannot recover a missing image.

For [advanced catalog apps](ADVANCED.md), the manager stops and copies the selected app and its private helpers together. These snapshots include databases and uploads inside the application directories. An Immich backup can therefore be as large as your original photo library. Restoring replaces that stack's current data, including photos and documents added after the snapshot. Take an independent copy first. Keep the restored database, signing keys and app data together. Tailscale state can authorize access to your network.

## Docker Compose projects

1. Select the project in **Stacks** and choose **Back up configuration**. This saves the manager's last reviewed model. Changes made on the host since registration or deployment need their own backup.
2. To recover, choose **Restore** under **Configuration backups**. Check ports, storage and permissions, then confirm **Restore configuration**. The manager redeploys that model and may recreate containers. Keep referenced files, build contexts and external resources available.
3. Inspect application and database health. A restored model can use different image contents if a tag has changed. Restore database and volume contents separately when needed.
4. The source files remain unchanged. The next **Deploy** or **Update** reads those files again. Reconcile them before deploying if you want the restored settings to persist.

Before applying a changed Compose model, the manager also saves the previous registered configuration. Image-only changes can leave the model identical. The manager stores these records under `worker/compose/<stack>/` in its installation directory. **Forget stack** removes the registration and leaves containers, source files and saved configurations in place. Re-register with the same project name, folder, files, profiles and environment selection to use matching snapshots. Catalog retention settings apply only to catalog backups.

## App catalog stacks

The default `my-stack` stack stores its data in `~/mediabox-web/appdata`. Other catalog stacks use `~/mediabox-web/appdata/projects/<stack>`. Paths below are relative to the selected stack's data directory.

1. From **Your apps**, open **Settings → Maintenance**. Under **Backups**, choose **Check backup space**. A new copy must fit before the manager can remove expired automatic copies.
2. Choose **Create backup**. The manager pauses running applications in this stack, copies and verifies their data in `backups/`, then resumes those applications. Allow for an interruption.
3. Check **Task history** and verify the applications resumed. Under **Settings → Automatic backups**, keep 1–100 automatic copies or use 0 to keep all. The default is three. Cleanup runs after successful scheduled backups and changes that create an automatic backup. Manual copies remain available.

To recover, use the same stack, server, Linux account, LAN address and [storage mounts](STORAGE.md). Allow space for a backup of the current apps and a working copy of the saved data. Under **Maintenance → Backups**, select **Restore** and confirm **Restore backup**. If setup opens with local backups available, expand **Restore from a backup**. Use **Restore in place** only for the original server and paths.

Restore replaces settings and saved app data, then starts the saved applications, including previously stopped ones. Verify accounts, application connections and storage before resuming work. The manager preserves replaced data in a private `.recovery-*` directory. If recovery is interrupted, stop the affected services and retain both copies. Never edit the checksum inventory to force a restore.

For daily or weekly schedules, encrypted copies and a replacement machine with a different address, see [Scheduled backups and replacement servers](BACKUPS.md).

## Original Mediabox migration and rollback

Follow the [import instructions](README.md#import-an-original-mediabox-server) for [tom472/mediabox](https://github.com/tom472/mediabox). Use **Stacks → Import Mediabox** to create a separate catalog stack. Back up the original, stop the old project and all database writers, and review the selected services, paths, credentials and manual steps. The importer reads the original settings and simple service names without executing the original files. It copies supported app folders and leaves media in place.

- Review custom bind paths separately. The importer expects a regular `.env`, exactly one original Compose file and the original application directory layout.
- Export MinIO objects separately. Resolve duplicate request databases before importing Seerr. Keep existing encryption keys and verify Speedtest history, Duplicati sources and Tdarr credentials where applicable.
- Verify sign-in, watch history, library paths, requests, queues and VPN routing. After verification, rerun the installer with `--detach-legacy`. Keep any original folders that still hold media.

**To switch back**, select the imported catalog stack, choose **Maintenance → Stop all** and verify all its services stopped. Start the original project alone. Shared media changes made since migration persist, and changes in the new application's database do not flow back automatically.

## Troubleshooting

- **Ownership** — Compare `id` and `stat` on reported paths. Prefer the application's own export or an ownership-preserving backup over recursive ownership changes.
- **Missing disk** — Restore the original mount and rerun the installer if the worker's view is stale. In the affected catalog stack, choose **Maintenance → Check storage** before restarting.
- **Lost login** — Rerun the installer with `--repair-code` from the same account and installation directory. It resets both manager logins and issues a new pairing code. Application accounts remain intact.
- **Unavailable menu** — Inspect the management containers with the commands below. Adjust the path for a custom installation and keep logs private.

```bash
sudo docker compose -p mediabox-management -f "$HOME/mediabox-web/compose.yaml" ps
sudo docker compose -p mediabox-management -f "$HOME/mediabox-web/compose.yaml" logs --tail 50
```
