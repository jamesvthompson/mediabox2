# PIA profile setup

These instructions cover the optional Deluge VPN and qBittorrent VPN catalog templates. Open **Stacks** and select the relevant catalog stack. For a project registered through **Advanced → Use Docker Compose**, manage VPN configuration through its own project files.

Use a supported PIA subscription and check that the Ubuntu host has a working `/dev/net/tun` before installing. The two client containers need NET_ADMIN. The private worker includes the OpenVPN profile helper, OpenSSL and curl.

1. Select a VPN client in setup or open **Settings → Add apps** from **Your apps**. Provide your PIA credentials in the administrator session. Keep provider credentials separate from the download client’s web login.
2. Choose **Load regions from PIA** or supply the provider’s exact region name. Loading the list contacts PIA. Check port forwarding availability with the provider if needed.
3. Review the plan and apply. For a new profile, the worker retrieves [PIA’s strong OpenVPN archive](https://www.privateinternetaccess.com/openvpn/openvpn-strong.zip) over HTTPS and validates the selected configuration and certificates. It preserves existing profiles. Review the [Binhex provider setup](https://github.com/binhex/arch-qbittorrentvpn#openvpn) if validation fails.
4. Sign in to the download client and keep transfers paused until you have checked the connection.

Profiles live in `qbittorrentvpn/openvpn` or `delugevpn/config/openvpn` under the selected catalog stack’s [data directory](../RECOVERY.md#app-catalog-stacks). If you manage profiles separately, use one unmodified provider profile with its referenced certificates. Stop the affected app first and keep a private, independent backup of the previous directory. Never add account credentials to profiles, test logs or repository files.

## Check the running connection

Wait for OpenVPN to connect. Open **Maintenance → Check VPN** and read the notice. Confirm only if you are comfortable sending HTTPS requests from the host network and each VPN client to [ipify](https://www.ipify.org/). That service sees the public source addresses. The check does not print or store the addresses, change firewall rules, start downloads or stop the tunnel.

The check performs these steps for each client.

1. Check that the running container uses the PIA OpenVPN settings. Verify IPv4 routes in both halves of the address space, the configured DNS server routes, the default-drop output policy and the absence of global IPv6 addresses.
2. Resolve the test hostname on the client and host. Confirm the test destination routes through the tunnel. Compare the public IPv4 address reported for the host with the address reported for the client under its configured user ID.
3. Recheck routes and container identity to catch tunnel changes and restarts. A failed check means the check could not confirm the expected setup. Leave transfers paused and correct the issue before trying again.

If the public addresses match, check whether the host already shares the same VPN exit. If a local DNS forwarder is detected, review the client’s nameservers. [Docker’s embedded resolver](https://docs.docker.com/engine/network/#dns-services) can forward queries to host DNS servers, so Mediabox cannot confirm its upstream path. If the client blocks access from the Compose network, verify the LAN settings. Avoid unrestricted networks.

### What still needs separate verification

These checks sample the active connection. They do not verify every firewall rule, the identity of the upstream recursive resolver or the behavior of a particular peer transfer. Test tunnel loss separately in an isolated, disposable installation with empty queues. Confirm that requests cannot leave the VPN client when the tunnel is down, then reconnect and repeat the live check. Do not disable the VPN or its firewall as a test.
