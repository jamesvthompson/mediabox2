# PIA profile setup

Only DelugeVPN and qBittorrentVPN require this step. Choose a server with port forwarding if you need incoming connections and verify the chosen region with PIA. A Linux host needs OpenSSL and a working `/dev/net/tun` device. These two containers require NET_ADMIN.

The installer offers an interactive region choice when the destination has no profile. The helper retrieves [PIA’s strong OpenVPN archive](https://www.privateinternetaccess.com/openvpn/openvpn-strong.zip) over HTTPS. It imports the selected profile and accompanying certificates into an empty directory. It does not write over an existing setup. Older Mediabox copies contained revocation lists that failed local OpenSSL parsing, so the release includes no static profiles.

For offline installation, obtain fresh provider files from PIA on another machine. Put one unmodified profile and any referenced certificate files into a dedicated directory. Run these commands from the checkout, replacing the sample source path.

```sh
python3 ovpn/check.py /path/to/one-profile
python3 ovpn/check.py qbittorrentvpn/openvpn --setup --source /path/to/one-profile
```

For Deluge, replace the destination with `delugevpn/config/openvpn`. The helper accepts plain PIA configurations and skips importing credentials. Follow [Binhex’s provider setup](https://github.com/binhex/arch-qbittorrentvpn#openvpn). Avoid non-provider files and arbitrary server overrides. A parser cannot establish provider identity on its own.

For a region change, validate the fresh directory first. Stop the affected client, retain a private backup of the previous profile directory outside the project and move it aside before setting up the fresh profile. Restart and verify the connection. If validation fails, obtain a current provider profile and retain the existing certificate checks.

File validation cannot verify connectivity or tunnel isolation. Before starting any queues, confirm the VPN client reports a connected tunnel and the expected public egress address. Test disconnect and reconnect with no active transfers, confirming traffic stops when the tunnel is down. If a client blocks a connection from the Compose network, verify its LAN network settings before granting access. Never configure an unrestricted network.

Run the offline tests from the project root with `python3 -m unittest ovpn.test_check`.
