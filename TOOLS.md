# Optional tools

Choose the tools you need in your catalog stack. The installer adds private services and creates their credentials. Open each app from Home after deployment. The ports below are defaults. Use the port shown in the reviewed plan if a port was busy.

| I want to… | Choose | Access | First step |
| --- | --- | --- | --- |
| Organize live TV streams | [Dispatcharr](https://dispatcharr.github.io/Dispatcharr-Docs/installation/) | LAN · 9191 | Create the first administrator immediately. |
| Extract archived downloads | [Unpackerr](https://unpackerr.zip/docs/install/configuration/) | LAN · 5656 | Sign in as `admin` with the installer password. |
| Track drive health | [Scrutiny](https://github.com/AnalogJ/scrutiny#readme) | Server only · 8091 | Choose the disks to monitor. |
| Receive app alerts | [Gotify](https://gotify.net/docs/install) | LAN · 8088 | Sign in as `admin` with the initial password. |
| Browse a dedicated shared folder | [FileBrowser Quantum](https://filebrowserquantum.com/en/docs/getting-started/docker/) | Server only · 8011 | Sign in as `admin` with the initial password. |

Keep these HTTP interfaces on a trusted network. For server-only apps, use a browser on the server or an SSH tunnel. For example, replace `user@server` with your SSH login, run `ssh -L 8091:127.0.0.1:8091 user@server` and open `http://127.0.0.1:8091` on your computer. Use port 8011 in both places for Quantum.

## Live TV

In Dispatcharr, add an M3U playlist you have permission to use. Add an XMLTV program guide if your provider offers one. Map channels to guide entries, test one stream, then use Dispatcharr’s tuner or playlist address in your player. Dispatcharr runs its database and queue in the same container. Recordings in `dispatcharr/recordings` count toward your [stack backups](RECOVERY.md). Allow space for them.

## Archived downloads

Open Unpackerr and connect the library manager that tracks your downloads. In the same stack, use `http://sonarr:8989`, `http://radarr:7878` or `http://lidarr:8686` with the corresponding API key. You can also configure a watched folder. Unpackerr waits until you set up a source.

Use the completed folder reported by your download client. The usual path is `/data/completed` or `/data/downloads/completed` with optimized imports. Older clients may use `/downloads/completed`. These paths refer to the same files, so choose one. Test a small archive before enabling cleanup. Unpackerr reads its sign-in password from the stack on every start.

## Drive health

Scrutiny starts with a private InfluxDB database and a collector. With no disks selected, the dashboard stays available and the collector skips both startup and scheduled scans. Selecting disks gives only the collector read access to those device nodes and the host’s device information. The collector needs `SYS_RAWIO` for SMART queries and `SYS_ADMIN` for NVMe. Review these permissions before applying. Some USB bridges and virtual disks cannot report SMART data.

After selecting a drive, check that its model and measurements appear. The collector runs at startup with selected drives and then daily at midnight. The dashboard has no built-in login, so keep it local.

## Alerts

In Gotify, create one application token for each sender. For example, add a Gotify notification in Uptime Kuma, enter `http://gotify:8080` for a sender in the same stack and paste its application token. Send a test alert and verify it in Gotify. Revoke a sender’s token if you stop using it. Change your initial admin password in Gotify.

## Shared files

Quantum can read, change and delete files inside `filebrowser-quantum/shared` in the selected stack. It sees that directory as `/srv`. Upload a test file and download it again before sharing access.

When [Syncthing](EXTRAS.md#personal-cloud) runs in the same stack, Quantum also sees `syncthing/Shared` as `/srv/Shared`. Only this dedicated folder is shared. Syncthing can propagate deletions made in Quantum to paired devices. Keep independent backups and review folder permissions before pairing.

The original FileBrowser and Quantum use separate databases and directories. If you import FileBrowser, keep the original intact and copy only the files you want from `filebrowser/shared` into Quantum’s shared folder. Recreate accounts and permissions in Quantum. You can change your initial password there. The installer uses it only when creating the database.
