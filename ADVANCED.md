# Advanced stacks

Start with a goal in **Advanced stacks**. Choose **Customize apps** to adjust the selection. You can use a separate stack for each project or add services to the same one. Each stack has its own network and data.

| Goal | Starting selection | What you choose |
| --- | --- | --- |
| Family photos | Immich | Where to keep an independent backup of uploaded originals |
| Digital filing cabinet | Paperless-ngx | An administrator account in the app and your first document |
| Server health | Uptime Kuma, Dozzle, Scrutiny, Gotify | A Gotify password and any disks to monitor |
| Live TV & channels | Dispatcharr, Tunarr | At least one player and your own sources or library |
| Private remote access | Tailscale | One or more supported apps, private links and an enrollment key |

The review shows a rough RAM and disk budget for a small installation. It includes background services. Uploads, recordings, media, model downloads, heavy processing and backup growth can require much more. The installer checks the web ports of new advanced apps and suggests a free port when possible. The review shows changes before anything starts. Home uses the approved port.

## Managed dependencies

The catalog declares the database, queue or worker owned by each app. These run and update with the app, stay off the home screen and use no public ports. **Check for update** refreshes only that app and its private helpers. The manager verifies the Compose configuration and PostgreSQL data version, checks the image digests and uses a verified backup before updating. Compatibility with every third-party release cannot be guaranteed. Back up to a different disk before upgrades. Removing an app retains its files and private settings.

See [VPN and private access](NETWORK.md) and [optional tools](TOOLS.md) for permissions and first steps.

## Photos, documents and playback history

Choose the app in the installer. Mediabox creates a password for each database and separate signing keys where needed. Only the app publishes a web port. Its database and queue run on a private Docker network in that stack. Open the app from Home on a trusted network and claim the first administrator account right away.

| App | Included services | First steps |
| --- | --- | --- |
| [Immich](https://docs.immich.app/install/docker-compose) | PostgreSQL with VectorChord, Valkey and local machine learning | Sign in on your phone and upload a test photo. The machine learning service needs internet access to download models on first use. |
| [Paperless-ngx](https://docs.paperless-ngx.com/setup/) | PostgreSQL and Valkey | Upload a copy of a document. For bulk imports, place copies in `paperless/consume`. Paperless removes successfully processed files from that folder. |
| [Tracearr](https://github.com/connorgallopo/Tracearr) | TimescaleDB and Redis | Connect an existing Plex, Jellyfin or Emby server and start a stream to confirm activity appears. |

Keep the stack on a local Linux filesystem. Photos live under `immich/data` and archived documents under `paperless/media` inside the stack's private application directory. These files, model caches and databases count toward the size of each full backup. Allow space for another copy before updating. Keep a separate off-host backup and protect it like the original library.

Restore the entire stack together so that uploads, metadata and credentials match. A PostgreSQL major-version change requires a separate database migration. Keep the existing data and use the app's migration instructions before changing database versions.
