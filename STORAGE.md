# Storage by stack

Open **Stacks** and select the project you want to change. A stack without media applications can run without any library or download folders.

## Docker Compose projects

The manager reads an approved project folder in place. Use the installer’s `--project` option for the folder containing the trusted Compose files. Keep that folder separate from other approved projects, media storage roots, the legacy installation and the manager itself. Use **Review registration** or **Review deployment** to inspect **Storage access**, including file binds and named volumes.

Define paths in your Compose files. Relative paths resolve under the project directory. Check that all source files, secrets, external mounts and volumes are available before deployment. A read-only project mount in the worker still allows services to write to host folders according to their Compose permissions. The catalog’s media picker, missing-disk checks and hardlink tests apply only to catalog stacks. Arrange your own startup dependencies for external storage and [back up persistent data separately](RECOVERY.md).

## App catalog stacks

From **Your apps**, open **Settings → Storage**. The default `my-stack` stack uses `~/mediabox-web/appdata/content`. Other catalog stacks use `~/mediabox-web/appdata/projects/<stack>/content`. Adjust the installation prefix if you used `--dir`. Each stack creates only folders its applications need.

Mount external disks on the host first and approve each external media folder with the installer’s `--storage` option. Those approvals are visible to all catalog stacks. Use the same absolute paths in the picker. Avoid multiple writers to the same library or download queue. Keep settings and backups outside shared media folders.

## Find existing folders

Choose **Find existing folders** in setup or **Storage**. Open the parent containing your media and review the proposed paths. The picker looks one level down for Movies, TV, TVShows, TV Shows, Music, MP3, misc and Downloads. It preserves capitalization. If there is no Downloads folder but the parent has `completed` or `incomplete`, check whether that parent is the correct queue location.

Uncheck any suggestion you want to skip, then choose **Use selected folders**. Ambiguous, missing and disabled fields keep their earlier values. Check every path before you apply, especially when combining disks. The picker never moves media.

## Choose a layout

- **Existing installation or multiple disks** — Keep each library at its current location, including its capitalization. Leave optimized imports off. A movie manager can import from another disk by copying.
- **New installation on one filesystem** — Use one dedicated parent with `downloads`, `movies`, `tv` and any other libraries you need beside each other. Enable optimized imports if Sonarr, Radarr or Lidarr should be able to hardlink files. Each manager gets write access to the entire parent under `/data`. Keep unrelated files out of it.
- **Playback only** — Select the libraries to share. Plex, Emby and Jellyfin get read-only media binds. Add a second movie folder for playback without changing Radarr’s destination.

The preview creates no media directories. Applying creates only paths consumed by the selected apps. A movie-only player needs no download queues. Selecting Sonarr also requires TV and completed downloads. Apps with dedicated subfolders, such as Audiobookshelf, use those under the other media folder. Existing media is never moved, renamed or recursively re-owned by setup. Keep a separate backup of your media.

## Example with existing drives

The following is one possible set of choices. Use the folders that already contain your files.

| Setting | Host folder | Plex / Emby | Jellyfin |
| --- | --- | --- | --- |
| Movies | `/media/movies` | `/data/movies` | `/media/movies` |
| Additional movies | `/media/content/Movies` | `/data/movies-2` | `/media/movies-2` |
| TV | `/media/content/TVShows` | `/data/tvshows` | `/media/tv` |
| Music | `/media/content/MP3` | `/data/music` | `/media/music` |
| Other media | `/media/content/misc` | `/data/misc` | `/media/misc` |

Choose the corresponding container paths in the player’s library settings. Additional locations are numbered in list order. Keep that order stable and avoid adding a pool and its individual disks as separate libraries.

With separate folders, Sonarr, Radarr and Lidarr see `/tv`, `/movies` and `/music`. Their completed queue is `/data/completed`. A downloader using `/media/content/downloads` can write to `/data/completed` and `/data/incomplete`. If downloads were set to the parent `/media/content`, keep that setting. The worker shares only its `completed` and `incomplete` children when it also contains a configured library, including through existing `/downloads` aliases. A library inside either queue is rejected.

**Check active queues before changing layouts.** Pause transfers, review category folders, custom save paths, watch folders and resumable items. Files directly under a shared parent or in other subfolders may no longer be visible to a downloader. Setup does not rewrite saved torrent paths or move partial files.

## Optimized imports

With the dedicated parent layout, use `/data/downloads/completed` and `/data/downloads/incomplete` in clients. Managers see `/data/<library folder name>`, preserving case. Players retain their normal paths. Switching an existing installation requires updating saved client paths and manager root folders.

The worker checks for a single mount and tests a temporary hardlink from the completed queue to each selected manager library during apply. The test cleans up after itself. This checks worker access and filesystem support. Actual imports still depend on application permissions and settings. A pool’s file placement can also affect individual links.

## Pool members and missing drives

For a mergerfs pool at `/media/movies` backed by `/media/easystore` and `/media/8tb`, mount both members and the pool, then approve all three mount points for the worker. List both member mount points for the pool in storage settings. The same procedure applies to additional disks such as `/media/data` when used in a pool. Use only the pool path for the library.

Each approved member must be independently mounted. Where mergerfs exposes its branch list, the worker compares it with the approved list. Otherwise it relies on the list you supply. Include every member. A pool and its members share capacity, so do not add their free-space figures together.

The worker checks host mount information, device visibility, permissions and saved identities before starting services. It prefers disk UUIDs when available and otherwise uses the mount source. The fallback cannot distinguish every disk replacement. If a check fails, restore the original mounts and recreate the worker if its view is stale. Review any intentional disk replacement before applying the new configuration. The manager never partitions, formats or mounts disks. Startup checks cannot prevent an unplugged disk from disrupting an already running application.

## Add, move or retire a drive

Open **Settings → Storage**. The location list shows approved directories and stacks using them. Use **Add location** for the server command. To replace a drive, mount and approve the new root alongside the old one. Follow the [verified copy procedure](RELEASE.md) for each folder with the relevant apps stopped. Keep an independent backup.

After checking the copies, choose **Replace location** for each stack. This preserves relative folder names and updates matching library and additional folder paths. Review each path before applying. Use the individual fields for renamed folders. Update pool members separately. Test playback and imports on the new drive before selecting **Retire** for the old approval. Files remain on disk.
