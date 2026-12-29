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

## Check the running connection

Pause transfers and wait for the client to report that OpenVPN has connected. Choose the VPN check in the menu or run the following in the checkout. The first command checks every installed VPN client. The second selects just Deluge.

```sh
./mediabox.sh vpn-check
./mediabox.sh vpn-check delugevpn
```

This is an optional live check. It needs `curl` on the host. Confirm only if you are comfortable sending a pair of HTTPS requests per client to [ipify](https://www.ipify.org/). That service can see the public source addresses of the host and the VPN. The command does not print or save the addresses. It does not change firewall rules, start downloads, or stop the tunnel.

The check performs these steps for each client.

1. Check that the running container uses the PIA OpenVPN settings. Verify IPv4 routes in both halves of the address space, the configured DNS server routes, the default-drop output policy and the absence of global IPv6 addresses.
2. Resolve the test hostname on the client and host. Confirm the test destination routes through the tunnel. Compare the public IPv4 address reported for the host with the address reported for the client under its configured user ID.
3. Recheck routes and container identity to catch tunnel changes and restarts. A nonzero result means the check could not confirm the expected setup. Leave transfers paused and correct the issue before trying again.

If the public addresses match, check whether the host already shares the same VPN exit. If a local DNS forwarder is detected, review the client’s nameservers. [Docker’s embedded resolver](https://docs.docker.com/engine/network/#dns-services) can forward queries to host DNS servers, so Mediabox cannot confirm its upstream path. If the client blocks access from the Compose network, verify the LAN settings. Avoid unrestricted networks.

### What still needs separate verification

These checks sample the active connection. They do not verify every firewall rule, the identity of the upstream recursive resolver or the behavior of a particular peer transfer. Test tunnel loss separately in an isolated, disposable installation with empty queues. Confirm that requests cannot leave the VPN client when the tunnel is down, then reconnect and repeat the live check. Do not disable the VPN or its firewall as a test.

Run the offline tests from the project root with `python3 -m unittest ovpn.test_check tests.test_vpncheck`. Hosted checks also exercise the route detector inside disconnected client images. Never add PIA credentials to repository files, test logs or public workflows.
