# Backups, migration and rollback

## Docker web manager

Use the original Linux account and host. Before a change, select **Maintenance → Create backup** and wait for verification. This briefly pauses running applications. The HTTPS menu remains available. Record the backup name. The default location is `~/mediabox-web/appdata/backups`. Store an independent offline copy of the full manager directory and back up media separately. Keep ownership, permissions and symlinks intact. Exclude the live IPC socket.

For a normal rollback, restore the media mounts first, then select the verified snapshot in **Maintenance**. Restore replaces the selected application data and manager preferences and starts the saved application set. Existing application data is kept under a private `.recovery-*` directory. Check the previous and restored applications, playback, libraries, queues and household sharing before removing any recovery files. A snapshot does not roll back edits made to media. The web pairing secret, account hashes and TLS identity are separate from application snapshots.

If the menu is unavailable, check `sudo docker compose -p mediabox-management -f "$HOME/mediabox-web/compose.yaml" ps` and the same command with `logs --tail 50` instead of `ps`. Treat logs as private. If a disk is missing, restore its original mount and rerun the installer to refresh the worker’s view. An interrupted install or a damaged image lock can require manual recovery. Do not point the installer at an unrelated project or overwrite missing control files. Preserve any remaining application data before attempting another restore.

For a stopped original installation, use [the browser import instructions](README.md#import-an-original-mediabox-server). The installer accepts one old directory with `--legacy`. Supply its media locations separately via `--storage`. If you approve the original `content` directory, keep it and its parent in place even after detaching the old settings. Switch back by stopping the new media applications in Maintenance, checking that all are stopped, then starting the original project from its own directory. Avoid concurrent writes.

## Earlier terminal workflow

The following commands apply only to the earlier terminal checkout. Use a local Docker host and the same Linux account that owns the installation. Start from the rebuild checkout. The original installation stays where it is.

## Upgrading an earlier rebuild

Back up and verify ownership before switching revisions. The new container user settings apply on startup. They do not change ownership of old files. If a backup reports an unexpected owner, retain the original tree and review the named app in isolation. Never change ownership recursively across the media library or the full checkout.

- **MeTube** now keeps its [queue, history and cookies](https://github.com/alexta69/metube) in the private `metube` directory. Before starting an updated instance, stop the old app and check for an existing `.metube` inside the miscellaneous media folder. Preserve a private backup. Copy the contents into the new empty `metube` folder with the correct owner. Reconcile any existing state separately. After verifying the new instance, remove any sensitive copies from shared storage.
- **Speedtest Tracker** requires its original `SPEEDTEST_KEY` when reusing stored data after a reset. Use the archived private settings or restore the verified backup. Keep the original Duplicati settings key too.
- **SQLite Browser** keeps desktop session files in memory. Save database copies under `/copies`. **Tdarr** regenerates its runtime ownership markers. The legacy **CouchPotato** image uses temporary, empty initialization hook directories. If you previously depended on custom hooks, review them separately before changing versions. Historical files remain on the host.

## Move from a legacy installation

1. **Inspect first.** Run `./legacy-migration-prep.sh --check-only /path/to/old`. This standalone script needs Bash, Python 3 and Docker access. Without a directory it checks `~/mediabox`. Every invocation is read-only. Prior archive and force flags are rejected. It reads local settings and service headings as text, then checks running Docker project labels. No legacy code or Compose configuration is executed.
2. **Confirm the source.** Check the printed project and services, disk mounts, real library paths, VPN credentials, and expected app directories. The importer supports standard Mediabox layouts with a single conventional Compose file, a regular `.env` and per-service directories such as `plex/` and `sonarr/`. Custom volume mappings, remote Docker hosts and external databases need separate verification and backups. Move no files yet.
3. **Protect the original.** Make independent, restorable backups of important data. Stop the old project with its trusted project-specific tools and repeat the check. Ensure no other container or process is writing the same databases. If the original project is still registered in Docker, choose a different name for the new one or use the original project's normal shutdown procedure to release the name. Preserve its data volumes.
4. **Import into a fresh, separate checkout.** Run `./mediabox.sh import /path/to/old`. Review services and paths before confirming. Keep host media paths pointing at the real libraries. If the legacy media lives under its own `content/`, leave that folder and its parent in place. Choose Seerr to copy a single existing Overseerr or Jellyseerr configuration. If both exist, reconcile them separately first.
5. **Check the copy.** Compare libraries, watch history, users and request history. Check an import, playback and a restart before retiring anything. Review Plex's existing authorization exceptions, rotate credentials previously exposed through Homer, and verify VPN behavior before downloads. The importer removes old Homer credential pages from the new copy only.

The importer refuses to overwrite existing application directories. If a later deployment step fails, preserve the failed checkout, resolve the reported problem and retry in a new, empty checkout. For rollback, stop the new project completely before restarting the unchanged old project. Never run two stacks against the same writable data. Writes to a shared media library after cutover require separate recovery.

## Create and restore a snapshot

Run `./mediabox.sh backup`. Expect downtime while the stack is quiesced and files are copied. The command prints the verified snapshot directory under `backups/`. Keep a private copy on another device with permissions and ownership intact.

A snapshot contains the selected applications' local data directories, settings, mount records, image digest lock and a versioned checksum inventory. The copy is checked before publication. It excludes the repository, unselected applications, external volumes, and separate download and media folders. Anything stored directly in an application directory counts as application data, which can include large caches or local backups. Budget for a complete extra copy and additional staging space on restore.

Run `./mediabox.sh restore /path/to/snapshot` using the directory that contains `manifest.json`. Use only trusted backups. Checksums detect accidental corruption but cannot establish the origin of a backup. Snapshots include private settings and are unencrypted. Keep them outside web roots and shared folders.

Restore targets the same project and host. Keep the matching source revision separately. The image lock identifies versions but does not store image layers. Retain working images locally where possible. Restore verifies a staged copy before replacing application data. Replaced files remain under a private `.recovery-*` directory. Review that directory and any logs before removing old copies. If interrupted by a power loss during replacement, leave the project stopped, preserve both sets of files and restore the complete verified snapshot before restarting.

## Automatic backups and free space

Run `./mediabox.sh backups` to preview the next backup. It reports free space, the estimated requirement and which older automatic snapshots would be eligible for removal after the next successful change. The preview does not stop services or remove files. Checking large backups can take time.

New installations keep three automatic snapshots. Upgrades without a retention setting and imports keep every backup until you opt in. Use `./mediabox.sh settings --keep-backups 5` to keep five, or choose `0` to keep every copy. The allowed range for bounded history is 1 to 100. Changing settings triggers its own backup, and lowering the limit can remove older automatic snapshots when that change succeeds. Make a manual backup first if you need a permanent copy.

An automatic snapshot is a rollback copy made before a stack change. These copies have names starting with `auto-`. The installer records them in a private, project-specific history file only when the deployment succeeds and retention is active. Cleanup runs at that point, with no background job. It checks ownership and verifies checksums before removing older managed copies. Manual backups, previous untracked snapshots, archived reset settings, pre-restore and pre-reset snapshots, failed deployment copies, changed folders and unknown files stay on disk. Copies made while cleanup was off remain outside automatic management.

Space estimates include file sizes, filesystem overhead and a 64 MiB reserve. Mediabox checks the offline inventory again before copying. The next copy must fit before any cleanup runs. If space is low, move verified historical copies to independent storage and check them before freeing local space. Leave additional room for Docker images, media, transcode caches and restores. A cleanup warning after a successful change leaves the stack running. Review the private history and any affected folders before removing files yourself.

## If a check fails

- **Ownership.** Compare `id` with the reported UID and GID and inspect the named path with `stat`. The unprivileged copier refuses files owned by another user or group, including container-created root-owned files. Check the application's supported user settings. For mixed ownership, use an administrator-managed, ownership-preserving backup, and arrange a separate offline copy using the application's documented migration or export process. Confirm that the copy can run under the intended UID and GID before importing it. Avoid recursive ownership changes on the source. Never run the installer as root.
- **Storage.** Reconnect missing drives, verify free space and check any nested mounts, special files or external links. The standard migration expects isolated app directories. Keep independent backups for custom mounted data.
- **Verification.** If a database changed during copying, stop its writers and retry. Keep the original data and use another verified snapshot if recovery validation fails. Do not edit the checksum inventory.
