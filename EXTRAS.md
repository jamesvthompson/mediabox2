# Files, books, recipes and Office documents

Start with a guided stack or add the apps individually. None of these apps require a media player. The review shows the actual ports and folders before installation.

| Guided stack | First step | Where to open it |
| --- | --- | --- |
| Personal cloud | Pair a device in [Syncthing](https://docs.syncthing.net/intro/getting-started.html) and share a test file. | Syncthing on the LAN at port 8384, FileBrowser Quantum on the server at 8011 |
| Digital library | Set the [Calibre-Web Automated](https://calibre-web-automated.org/docs/start/docker/) password before importing ebooks. | Server only at 8083 |
| Family organizer | Change the initial [Mealie](https://mealie.io/documentation/getting-started/installation/installation-checklist/) email and password, then save a recipe. | Server only at 9925 |
| Home office or Digital filing cabinet | Turn on **Support Office documents and emails** for searchable Office files. | Paperless-ngx on the LAN at 8010 |

For a server-only app, use a browser on the server or an SSH tunnel. For Mealie, replace `user@server` with your SSH login and run `ssh -N -L 9925:127.0.0.1:9925 user@server`. Open `http://127.0.0.1:9925` on your computer while the tunnel is open. Use the port from the review in both places if it changed. The server-only apps remain local after you change their passwords.

## Personal cloud

1. Sign in to Syncthing as `admin` with your installer password. Change it in Syncthing whenever needed. The installer sets it only on first launch.
2. Add a device you trust and verify its device ID. If discovery fails, configure the server address on that device as `tcp://SERVER-IP:22000`. Replace `SERVER-IP` with the server’s LAN address. The stack uses [TCP and UDP port 22000](https://docs.syncthing.net/users/firewall.html) for transfers. The optional [Tailscale link](NETWORK.md) opens the console. Pairing still happens in Syncthing.
3. If FileBrowser Quantum is in the same stack, share `/var/syncthing/Shared` in Syncthing. Open **Shared** in Quantum and check that a test file arrives on the paired device. The default Sync folder stays separate. If you install Syncthing alone, try `/var/syncthing/Sync` instead.

Anyone with write access in Quantum can change or delete files in **Shared**. Those changes can reach every paired device. Keep an independent backup. Removing Quantum leaves the files under `syncthing/Shared` in the stack’s application directory.

## Digital library

On a fresh installation, use `admin` and `admin123`, then change the password. Add a book through the web interface or place a **copy** in `calibre-web-automated/ingest`. Processing removes files from that folder. Use `calibre-web-automated/originals` for files you want to keep. The managed library lives in `calibre-web-automated/library`. Komga and Audiobookshelf have separate libraries.

## Family organizer

On a fresh installation, use `changeme@example.com` and `MyPassword`. Change both values before adding recipes or inviting other people. Public signup starts disabled. Keep the stack’s `mealie` directory on a [local filesystem](https://mealie.io/documentation/getting-started/installation/sqlite/) so its SQLite database can lock files reliably.

## Home office

[Paperless-ngx](https://docs.paperless-ngx.com/configuration/#tika) handles scans and PDFs on its own. With Office support enabled, Apache Tika extracts text and Gotenberg converts files to PDF. Mediabox runs both on an internal network with no published ports. They update together and have no separate Home links. Turn off the option to remove both helpers and keep your Paperless archive.

Test an Office file by uploading a copy, searching for a phrase and opening its PDF preview. Keep synced originals separate from `paperless/consume`. Paperless removes files from that folder after processing.

## Backups

[Stack backups](RECOVERY.md) include synced folders, the ebook library, original uploads, recipes and the Paperless archive. These can substantially increase backup size. Allow space for a second copy and protect backups like the original files. A Syncthing backup includes the device identity. Stop the old instance before restoring onto another server.
