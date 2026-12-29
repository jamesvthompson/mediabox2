# Connect your apps

Run `./mediabox.sh setup` to see the links and first actions for just your apps. Finish sign-in on a trusted network and set unique credentials. The automation uses the local machine’s IPv4 address over HTTP. It does not support remote Docker contexts, reverse-proxy subpaths or custom TLS endpoints.

## Set up your player

On a **new Jellyfin installation**, the terminal can create the first administrator and add Movies, TV Shows and Music. Choose the folders, decide whether to use online metadata or local artwork and descriptions, and enter a unique password twice. Confirm the final prompt to make changes. The installer sends the password directly to the local server and keeps it out of its settings and logs. Use the browser for an existing, imported or partially configured account. If a scan or library step fails after the account is created, sign in there to finish it.

For browser setup, open the player and select folders **inside its container**. You can stop after verifying playback if you only need a player. Use the last column when another app in the same stack asks how to reach your server.

| Player | Browser port | TV | Movies | Music | Other media | Internal host and port |
| --- | --- | --- | --- | --- | --- | --- |
| Plex | 32400/web | `/data/tvshows` | `/data/movies` | `/data/music` | `/data/misc` | `plex:32400` |
| Jellyfin | 8096 | `/media/tv` | `/media/movies` | `/media/music` | `/media/misc` | `jellyfin:8096` |
| Emby | 8696 | `/data/tvshows` | `/data/movies` | `/data/music` | `/data/misc` | `emby:8096` |

## Prepare a download client

Set the completed directory to `/data/completed` and the temporary directory to `/data/incomplete`. Keep category subfolders under the completed directory. If you kept previous paths, verify the reported file path exists inside the importer or configure an explicit remote path mapping. The installer creates directories and mounts them. You still need to choose those paths in the client. For a VPN client, verify routing and its kill switch before starting any transfer.

## Check and apply

Run `./mediabox.sh doctor` for a read-only preview. Use `./mediabox.sh connect` to see the same plan and confirm that you want to test and add missing links. Answer no to leave the connections alone. This is a separate step from launching containers. Review the output for each app. A later failure leaves earlier successful additions in place. Run the check again after making any corrections.

| Result | What to do |
| --- | --- |
| **OK** | A check passed or no automatic connection is available. Existing connections are checked by destination and enabled status. Test changed credentials in the app. |
| **Plan** | Review the proposed change. Connect will ask for confirmation unless you supplied `--yes`. |
| **Next** | Follow the relevant instruction in the app. These reminders can recur because Mediabox does not track manual setup. |
| **Review** | Check the named app and retry. Unresolved errors return a nonzero exit status. |

| Link | What Mediabox does |
| --- | --- |
| Sonarr and Radarr | Checks the library roots and can add `/tv` to Sonarr and `/movies` to Radarr. |
| Prowlarr | Adds Sonarr and Radarr via their internal service URLs using add-only sync. Add and test your own indexers. |
| SABnzbd | Reads its local API key, creates missing `tv-sonarr` or `movies-radarr` categories for new links, and tests port 8080 inside Compose. The browser uses host port 8085. |
| qBittorrent VPN | Uses the Web UI username and password on port 8080. Finish Web UI setup first. |
| Deluge VPN | Uses the Web UI password on port 8112. The daemon password is a separate setting. |
| NZBGet | Uses the configured Web UI username and password on port 6789. |

For applications, Mediabox reads the API key from the local `config.xml` in each application folder. For SABnzbd it reads `sabnzbd/sabnzbd.ini`. A new connection uses the installed API’s own schema and connection test before saving, then checks the saved destination. Existing entries are left untouched, including disabled clients. If multiple clients require passwords, select one when prompted. Run Connect again in a terminal to configure each remaining client with its own credentials. SABnzbd can be registered in the same run.

Mediabox does not change Web UI passwords. Enter the download client’s existing credentials only when prompted. They are submitted to the selected library managers, which persist the connection in their own databases. Keep application backups private. Never paste API keys into a shell command, a screenshot or a dashboard.

## Finish setup

1. Add and test your indexers in Prowlarr. Test each connection in the relevant app. Preserve VPN controls and authentication if troubleshooting.
2. For household requests in Seerr, select your server and libraries, then add the managers and choose profiles and roots. Use `sonarr:8989` with `/tv` and `radarr:7878` with `/movies`. Use these same manager addresses for Bazarr.
3. Set up optional library apps directly. Lidarr needs `/music`, indexers and a download client. Navidrome reads `/music`, Komga reads `/data`, and Audiobookshelf uses `/audiobooks` and `/podcasts`.
4. Verify with an authorized sample. Confirm it reaches the selected client, imports once, appears after a scan and plays from another device.

## Optional Tdarr worker

Select `tdarr` for the server or `tdarr-node` to include the dedicated worker and its required server. For a new worker installation, choose a first admin password at the terminal. Sign in as `admin`. Existing accounts retain their passwords. Mediabox generates a separate service key and keeps both settings in the private `.env`. Docker administrators can also inspect container environment values.

Check for **MediaboxWorker** under Nodes before scheduling jobs. The worker talks to `http://tdarr:8266` and uses its own configuration and logs under `tdarr/worker`. The server and worker see matching media and cache paths. A previous shared configuration stays under `tdarr/configs`. Review any custom worker settings before processing real files. Remove retired API keys in Tdarr after removing a worker. See [authentication](https://docs.tdarr.io/docs/other/authentication/) and [container health checks](https://docs.tdarr.io/docs/installation/docker/run-compose/).

## Dashboard privacy

Choose either Homer or Dashy. Deployments regenerate its configuration from the selected modules and their public link metadata. Treat `homer` and `dashy` as public web roots. Keep notes, tokens and backups out of these folders. Local icons are used when available. Other services receive a generic icon.

Previous Homer releases could publish credentials in `env.txt` and `mediaboxconfig.html`. The generator removes those known files plus old port lists. Remove any remaining copies from old servers and browser caches, and rotate credentials that appeared there or were reused elsewhere. The dashboard does not replace authentication on individual services.

## Verification and upstream documentation

- [Sonarr API](https://github.com/Sonarr/Sonarr/blob/develop/src/Sonarr.Api.V3/openapi.json)
- [Radarr API](https://github.com/Radarr/Radarr/blob/develop/src/Radarr.Api.V3/openapi.json)
- [Prowlarr API](https://github.com/Prowlarr/Prowlarr/blob/develop/src/Prowlarr.Api.V1/openapi.json)
- [Radarr path mapping](https://radarr.video/docs/download_clients)
- [Homer directory permissions](https://github.com/bastienwirtz/homer/blob/main/docs/troubleshooting.md)
- [Dashy local icons](https://docs.dashy.to/docs/icons/)

`python3 -m unittest discover -s tests -p test_integrations.py` exercises both dashboard formats and local API fixtures, including redirects, failed tests, duplicate connections and credential redaction. The disposable CI smoke run checks Compose models and a clean Jellyfin and Homer installation. It cannot verify personal credentials, streaming devices or a provider’s VPN.
