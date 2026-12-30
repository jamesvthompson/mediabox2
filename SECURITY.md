# Security and privacy

Use Mediabox on a trusted private network. Keep the manager and application ports off the public internet. Treat manager administrators, the installation account, the worker and anyone with access to Docker as server administrators.

## First sign-in

1. Review the installer and its source. Use a regular Ubuntu account and a dedicated, private installation directory. For a release test, specify the reviewed full commit ID with `--revision`.
2. Compare the browser's certificate fingerprint with the value printed on the server before entering the one-use pairing code. Stop if they differ. Protect the terminal output and the files under `~/mediabox-web`.
3. Use a unique administrator password. Household access shows only shared app links. Each app has its own access controls, so finish its setup and change default credentials before sharing it.

If an older installation reused the administrator password for household access, **change the administrator password immediately**. This signs everyone out. New password changes require distinct passwords. If locked out, run the installer with `--repair-code` on the server to reset both manager accounts and pair again. Rotate exposed app credentials separately.

## What has access

- The HTTPS container has its own state and a private socket to the worker. The worker has host networking and controls Docker. Both run as the installation user with read-only container filesystems, dropped capabilities and designated writable mounts.
- Approve only the storage folders you need. The worker reads the original Mediabox folder and registered Compose folders through read-only mounts. Explicitly approved media paths can be writable. A deployed Compose file can request additional host mounts and privileges through Docker. Review every project and its images before deployment.
- Dozzle, Glances, Netdata, Portainer and Watchtower request the Docker socket. Treat them as trusted administrators even when the socket mount says read-only. Review disk, VPN and GPU permissions in the installation plan.
- Release lookups contact upstream services such as GitHub, Docker Hub and Plex. Image checks contact registries. These services can see the requesting network address and requested project or image. A release date alone does not verify which image is installed.

## Backups and support

Local snapshots, resolved Compose settings and app folders can contain plaintext secrets. Sharing a backup with Duplicati grants it access to the contents. Configure a separate encrypted destination and test recovery. Keep independent copies of media, manager files and external data. Restore only trusted backups. See [Backups](BACKUPS.md) and [Recovery](RECOVERY.md).

Report suspected security issues privately to a maintainer. Include the revision, expected behavior and observed result. Review the diagnostics download before sharing it. Keep raw logs, screenshots of credentials, pairing codes, Plex claim tokens, environment files and backups private.
