# Connect your apps

Start the selected services first. Finish each app’s first-run wizard on your trusted network and set unique sign-in credentials. Keep these services private. The automation uses the local machine’s IPv4 address over HTTP. It does not support remote Docker contexts, reverse-proxy subpaths or custom TLS endpoints.

## Check and apply

Run `./mediabox.sh doctor` for a read-only preview. Use `./mediabox.sh connect` to see the same plan and confirm that you want to test and add missing links. Answer no to leave the connections alone. This is a separate step from launching containers. Review the output for each app. A later failure leaves earlier successful additions in place. Run the check again after making any corrections.

| Link | What Mediabox does |
| --- | --- |
| Sonarr and Radarr | Checks the library roots and can add `/tv` to Sonarr and `/movies` to Radarr. |
| Prowlarr | Adds Sonarr and Radarr via their internal service URLs using add-only sync. Add and test your own indexers. |
| SABnzbd | Reads its local API key, creates missing tv-sonarr or movies-radarr categories for new links, and tests port 8080 inside Compose. The browser uses host port 8085. |
| qBittorrent VPN | Uses the Web UI username and password on port 8080. Finish Web UI setup first. |
| Deluge VPN | Uses the Web UI password on port 8112. The daemon password is a separate setting. |
| NZBGet | Uses the configured Web UI username and password on port 6789. |

For applications, Mediabox reads the API key from the local `config.xml` in each application folder. For SABnzbd it reads `sabnzbd/sabnzbd.ini`. A new connection uses the installed API’s own schema and connection test before saving, then checks the saved destination. Existing entries are left untouched, including disabled clients. An existing entry confirms the saved destination only. Test connectivity in that application after a password change. If multiple clients require passwords, select one when prompted. Run Connect again to configure each remaining client with its own credentials. SABnzbd can be registered in the same run.

Mediabox does not change Web UI passwords. Enter the download client’s existing credentials only when prompted. They are submitted to the selected library managers, which persist the connection in their own databases. Keep application backups private. Never paste API keys into a shell command, a screenshot or a dashboard.

## Finish setup

1. Set your client’s completed directory to `/data/completed` and temporary directory to `/data/incomplete`. Use distinct categories such as `tv-sonarr` and `movies`. Check that category subfolders stay inside the completed directory. If you kept previous paths, verify the reported file path exists inside the importer or configure an explicit remote path mapping.
2. Check each app’s Test action under Settings. If the VPN client blocks connections from the Compose network, review its provider settings and allowed networks. Preserve its kill switch. Do not disable authentication or expose ports to the internet to make a test pass.
3. Sign in to your media server and select its mapped folders. Plex uses `/data/tvshows` and `/data/movies`, Jellyfin uses `/media/tv` and `/media/movies`. Confirm the existing library before changing established paths.
4. For household requests, sign in to Seerr, choose your server and libraries, then add the managers and choose the appropriate profiles and roots. Use `sonarr:8989` and `radarr:7878` inside the Compose network. A server login, provider choice and quality preferences need your input.
5. Verify with an authorized sample. Confirm it reaches the selected client, imports once, appears after a scan and plays from another device. A running container alone does not verify the entire flow.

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
