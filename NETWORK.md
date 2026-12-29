# Private access and VPN downloads

Choose **Tailscale** to open selected applications when away from home. Choose **qBittorrent via Gluetun** to send that download client's traffic through a VPN provider. They work independently. Neither option moves the host, the Mediabox manager or the other applications onto a VPN.

## Open selected applications with Tailscale

1. In the Tailscale admin console, [enable MagicDNS and HTTPS](https://tailscale.com/kb/1153/enabling-https). Use a stack name you can share. Certificate transparency logs record the machine's full DNS name.
2. Create a [one-off auth key](https://tailscale.com/kb/1085/auth-keys) for a persistent device. Leave **Reusable** and **Ephemeral** off. Approve the device if your network requires approval.
3. In Mediabox, select **Tailscale** alongside the apps you want to access. Select each app to share, enter the auth key and check the review. The installer rejects empty selections, custom addresses, unlisted administrative tools and apps outside this stack.
4. Find the new device in [Machines](https://login.tailscale.com/admin/machines). Restrict access to the intended people and ports in your [tailnet policy](https://tailscale.com/kb/1337/policy-syntax). The selection controls **which apps** are served. Your tailnet policy controls **who** can connect.
5. Connect your phone or laptop to Tailscale. Use the device's full name and the private HTTPS port, for example `https://my-stack.tail1234.ts.net:8096/`. Use the actual assigned name, which can include a suffix. Complete the app's own sign-in. Check an unselected app is unavailable over this device's Tailscale address.

| Application | Private HTTPS port |
| --- | ---: |
| Jellyfin | 8096 |
| Plex | 32400 |
| Emby | 8696 |
| Seerr | 5055 |
| Ombi | 3579 |
| Navidrome | 4533 |
| Audiobookshelf | 13378 |
| Komga | 25600 |
| Immich | 2283 |
| Paperless-ngx | 8010 |
| Syncthing console | 8384 |

Sharing the Syncthing console gives eligible tailnet users access to its sign-in page. Keep its administrator password private. Syncthing pairs its own devices separately. The HTTPS link does not share the sync protocol or FileBrowser.

These ports stay the same if the installer moves a LAN link to resolve a conflict. [Tailscale Serve](https://tailscale.com/kb/1312/serve) forwards HTTPS to each chosen app on Docker's private network. The Tailscale container uses [userspace networking](https://tailscale.com/kb/1112/userspace-networking) with no host ports, Docker socket, host networking, exit node, subnet routing or public Funnel. Existing LAN links and application authentication still apply. Avoid enabling login bypass based on proxy headers.

### Sign-in and recovery

The installer temporarily stages the auth key in `tailscale/.mb-enroll` during startup. It removes the file after success or failure. Normal restarts reuse the identity in `tailscale/tailscaled.state`. The key is excluded from the saved settings and rendered Compose configuration.

- **Startup timed out.** Check device approval, MagicDNS, HTTPS and network access. A consumed key cannot be used again. If sign-in did not complete, enter a fresh one-off key when prompted. After an abrupt shutdown, revoke any unused key and check for a leftover `.mb-enroll` file before a backup.
- **An app is unreachable.** Confirm it works locally, is selected for private access and has the correct HTTPS port. Check the full device name and tailnet policy. Some apps require a trusted origin or external URL in their own settings.
- **Changing tailnets, revoking access or replacing the identity.** Remove Tailscale from the stack and revoke the device in the Tailscale console. Removing the app retains its files. To enroll a different device, move the stopped stack's `tailscale/` folder to a protected location outside the stack first. Add Tailscale again with a new one-off key.
- **Restoring a backup.** Treat the saved state as a device credential. Stop the original instance before restoring and never run two copies of a device identity. If the old device was revoked, enroll a new one.

## Download through Gluetun

1. Choose **qBittorrent via Gluetun**. Use a Linux Docker host with `/dev/net/tun` available. Only the VPN container gets the tunnel device and `NET_ADMIN` capability.
2. Select a provider and enter its manual connection credentials. Choose a plan that permits the intended traffic.

   | Provider | What to enter |
   | --- | --- |
   | [Proton VPN, WireGuard](https://protonvpn.com/support/wireguard-configurations/) | Generate a WireGuard configuration and copy only the base64 `PrivateKey` value. |
   | [Proton VPN, OpenVPN](https://protonvpn.com/support/linux-openvpn) | The separate OpenVPN username and password from Proton VPN. |
   | [NordVPN, OpenVPN](https://github.com/qdm12/gluetun-wiki/blob/latest/setup/providers/nordvpn.md) | The service credentials from the manual setup section of Nord Account. |
   | [Private Internet Access, OpenVPN](https://github.com/qdm12/gluetun-wiki/blob/latest/setup/providers/private-internet-access.md) | The VPN username and password for manual OpenVPN connections. |

3. Install and wait for the VPN health check. Open qBittorrent from **Your apps**. The usual LAN port is 8090. The [LinuxServer image](https://docs.linuxserver.io/images/docker-qbittorrent/) creates a temporary password for `admin` at startup. Read it privately in the `gluetun-qbit` container log on the host. The manager redacts password lines. Change the login in qBittorrent's Web UI settings before adding downloads.
4. Keep transfers paused until you verify the provider, connection and exit location. For another app in this stack, use `gluetun` as the download client's host and the port shown in the plan. Enter the qBittorrent login, separate from your VPN credentials.

The worker starts the client only after Gluetun reports a healthy tunnel. The client shares Gluetun's network namespace and its firewall, with no independent network or published ports. The manager publishes the web interface through Gluetun. No incoming peer port, public proxy, VPN control API or LAN bypass is configured. Use the manager to restart the pair together.

If startup fails, check the provider credentials and tunnel device before retrying. Gluetun reads [private credential files](https://github.com/qdm12/gluetun-wiki/blob/latest/setup/advanced/docker-secrets.md) from `gluetun/` to reconnect after a reboot. Protect the files, the `gluetun-qbit/` client configuration and all [backups](RECOVERY.md). Removing the app retains this data. Existing PIA clients and their [region profiles](ovpn/README.md) are separate installations. Adding Gluetun does not convert an imported client or transfer its queue.

## Test boundaries

`python3 -B tests/test_network_tools.py` checks validation, limited sharing, credential storage and rollback without Docker. The Ubuntu guest checks in `tests/network_smoke.py` use throwaway values and isolated networking after pulling images. They check failed VPN startup, the client interface on loopback, Tailscale's unprivileged daemon and generated Serve configuration. Live provider authentication, tunnel traffic, certificate issuance and access from another Tailscale device require the operator's accounts.
