# Connect applications in a catalog stack

Start on **Your apps**. To switch stacks, open **Stacks** and select a catalog stack. The **Settings** menu gives you access to **Storage** and **Maintenance** for that stack. For a project added through **Advanced → Use Docker Compose**, configure links and service names in your own files and applications.

Open each installed app, finish sign-in and set a unique password. Use the manager on a trusted LAN. The manager uses HTTPS, but the worker connects to application APIs over HTTP at the server’s local IPv4 address. Remote Docker contexts, proxy subpaths and custom TLS endpoints are unsupported.

## First-run checklist

Review **Connect supported apps after installation** on a fresh stack containing Sonarr or Radarr. With the option enabled, the installer checks the library roots and adds missing Prowlarr and SABnzbd links when those apps are present. It retries starting services briefly. Existing entries stay unchanged. An incomplete connection leaves a setup task and the installed apps remain available.

The installer skips automatic linking for legacy imports and reused app folders. Use **Settings → Setup checklist** to return to hidden tasks. Use **Test** on the connections step to inspect matching entries, then **Connect apps** to add missing links. The test checks the configured entries. Verify external services, credentials and downloads in their own apps.

## Set up a media server

For a new Jellyfin server, choose **Set up Jellyfin** below the app links. Enter a separate administrator name and password, select the libraries to scan and choose whether to use only local artwork and metadata. The manager sends the password to Jellyfin without saving it in its settings. If setup stops after account creation, sign in to Jellyfin to finish.

For Plex, Emby or manual Jellyfin setup, choose the folders **inside the player**. The last column is for other containers on the same stack network.

| Player | Browser port and path | TV | Movies | Music | Other media | App address |
| --- | --- | --- | --- | --- | --- | --- |
| Plex | `32400/web` | `/data/tvshows` | `/data/movies` | `/data/music` | `/data/misc` | `plex:32400` |
| Jellyfin | `8096` | `/media/tv` | `/media/movies` | `/media/music` | `/media/misc` | `jellyfin:8096` |
| Emby | `8696` | `/data/tvshows` | `/data/movies` | `/data/music` | `/data/misc` | `emby:8096` |

Additional read-only folders use numbered paths such as `/media/movies-2` in Jellyfin or `/data/movies-2` in Plex and Emby. If you add folders later, update the libraries in your player. Play a title from a second device. For playback alone, you can stop here.

## Optional media tools

- **WatchState** runs on 8087. Create its account and back up each player's watch history. Connect the servers, match the users and verify that the same title matches across the different paths in the player table above. Test [one-way sync](https://github.com/arabcoders/watchstate/blob/master/guides/one-way-sync.md) from the server with the history you want to keep. Check a few titles before enabling two-way changes. No library folder access is required.
- **Profilarr** runs on 6868. Sign in, link Sonarr or Radarr using that app's API key and review changes to a single profile before applying it. The [optional parser](https://github.com/Dictionarry-Hub/profilarr#installation) for testing custom formats and quality profiles is outside this template. Linking and profile sync work independently.

## Set download and import paths

Choose the column that matches **Storage → Advanced storage → Use a shared parent folder for hardlinks**. The player paths above stay the same.

| Setting | Off · separate folders | On · shared parent |
| --- | --- | --- |
| Download client, completed | `/data/completed` | `/data/downloads/completed` |
| Download client, temporary | `/data/incomplete` | `/data/downloads/incomplete` |
| Sonarr TV root | `/tv` | `/data/TVShows` if the folder is `TVShows` |
| Radarr movie root | `/movies` | `/data/Movies` if the folder is `Movies` |
| Lidarr music root | `/music` | `/data/MP3` if the folder is `MP3` |

With a shared parent, match the exact library folder name and capitalization under `/data`. The download folder must be named `downloads`. See [Storage](STORAGE.md) for layout requirements. Set the queue paths in the client and keep categories under the completed folder. Verify the importer sees the same completed path before using a remote path mapping.

For a VPN client, pause transfers and run **Maintenance → Check VPN**. This contacts `api.ipify.org` from the server and VPN client to compare public addresses. Verify the kill switch separately before starting transfers.

## Check and add connections

1. Open **Maintenance → Check connections**. Open the task in **Task history** to see the read-only results.
2. Review each line. **OK** means the check passed or no automatic link applies. **Plan** describes a proposed addition. **Next** indicates a manual step. **Review** means you should check the named app, even if the task completed.
3. Choose **Maintenance → Connect apps**. For a password-based client, select it and enter its existing Web UI credentials. Confirm with **Connect apps**. Repeat for each additional password-based client. SABnzbd can connect in the same run.
4. Recheck the results. Successful additions remain if another step fails. Existing connections, including disabled ones, are left in place. Test any changed credentials in the app.

| Link | What the worker does |
| --- | --- |
| Sonarr and Radarr | Checks and adds missing library roots using the selected layout. |
| Prowlarr | Registers Sonarr and Radarr using internal service addresses and add-only sync. |
| SABnzbd | Creates missing `tv-sonarr` and `movies-radarr` categories for new links. Uses `sabnzbd:8080` internally and port `8085` in the browser. |
| qBittorrent VPN | Uses the Web UI username and password at `qbittorrentvpn:8080`. |
| Deluge VPN | Uses the Web UI password at `delugevpn:8112`. The daemon password is separate. |
| NZBGet | Uses the Web UI username and password at `nzbget:6789`. |

The worker reads API keys from each manager’s `config.xml` and `sabnzbd/sabnzbd.ini`. It uses the installed API’s schema and connection test before saving a new link, then verifies the destination. Library managers store credentials in their databases. Keep backups private and API keys out of screenshots and dashboards.

## Finish in the apps

- Add and test indexers in Prowlarr. In Seerr, choose the player, libraries, profiles and the roots above. Use `sonarr:8989` and `radarr:7878` in Seerr and Bazarr.
- Configure Lidarr’s root, indexers and client manually. Navidrome reads `/music`, Komga reads `/data`, and Audiobookshelf uses `/audiobooks` and `/podcasts`.
- Test with an authorized sample. Confirm the client receives it, the manager imports it once, and the player scans and plays it.

## Optional Tdarr worker

Select **Tdarr** for the server alone or **Tdarr-Node** to include the worker and its required server. For a new worker, enter the initial administrator password in **Application credentials**. Sign in to Tdarr as `admin`. Existing accounts retain their passwords. Mediabox generates a service key and stores both settings in the private `.env`. Docker administrators can inspect container environments.

Check for **MediaboxWorker** under Nodes. It connects to `http://tdarr:8266`, keeps configuration and logs under `tdarr/worker`, and shares the server’s media and cache paths. Test a copy before scheduling work. Revoke retired keys in Tdarr after removing a worker. See [authentication](https://docs.tdarr.io/docs/other/authentication/) and [container health checks](https://docs.tdarr.io/docs/installation/docker/run-compose/).

## Open your apps

Home lists the stack’s apps and opens each reachable web interface in a new tab. Use **Settings → Add apps** or **Settings → Update stack** to make changes. Each app handles its own authentication.

## Upstream references

- [Sonarr API](https://github.com/Sonarr/Sonarr/blob/develop/src/Sonarr.Api.V3/openapi.json)
- [Radarr API](https://github.com/Radarr/Radarr/blob/develop/src/Radarr.Api.V3/openapi.json)
- [Prowlarr API](https://github.com/Prowlarr/Prowlarr/blob/develop/src/Prowlarr.Api.V1/openapi.json)
- [Radarr path mapping](https://radarr.video/docs/download_clients)
