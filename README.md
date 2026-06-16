# os-omada — TP-Link Omada integration for OPNsense

Integrates an [OPNsense](https://opnsense.org/) firewall with a
[TP-Link Omada](https://www.tp-link.com/omada-sdn/) controller via the
**Omada Open API**.

When OPNsense (rather than an Omada gateway) runs DHCP, the Omada controller
only sees client MAC addresses without names. This plugin pushes the names
OPNsense already knows to the controller, and shows an Omada overview on the
dashboard.

## Features

- **Hostname sync** — pushes names to the controller's clients, merged from:
  - active dnsmasq DHCP leases
  - dnsmasq host entries (reservations *and* DNS-only overrides, the latter
    resolved to a MAC via the ARP table)
  - the firewall's own interfaces (named after the system hostname)
- **Scheduled sync** via a configurable cron interval, plus a *Sync now* button.
- **Setup wizard** — probe the controller (auto-detects the controller ID and
  upgrades the URL to HTTPS) and pick the site.
- **Dashboard widget** — device (AP/switch/gateway) online counts and total
  client count, linking to the controller.

## Requirements

- OPNsense (tested on 26.1).
- An Omada controller with an **Open API** application in *Client* mode:
  *Global view → Settings → Platform Integration → Open API → Add New App*.
  You get a Client ID and Client Secret; admin/edit rights are required to set
  client names.

## Configuration

1. **Services → Omada**, enter the controller base URL (just the IP works — use
   **Test** to detect the controller ID and correct the scheme/port).
2. Enter the Open API Client ID / Secret, click **Test & load sites**, pick the
   site, enable **Sync hostnames**, choose a sync interval, and **Save**.
3. Optionally click **Sync now**; add the *Omada Overview* widget to the
   dashboard.

## Note on IP / fixed-address sync

Setting fixed client IPs in Omada requires an **Omada gateway** acting as the
DHCP server; with a third-party DHCP server (OPNsense) the controller does not
expose the reservation endpoints, so IP sync is intentionally not implemented.
DHCP reservations stay in OPNsense.

## Installation (development)

The plugin follows the standard OPNsense layout. On a test OPNsense, copy the
`src/opnsense/` tree into `/usr/local/opnsense/`, then:

```sh
service configd restart
```

For packaging it is meant to live as `net-mgmt/omada/` inside a checkout of
[opnsense/plugins](https://github.com/opnsense/plugins) (`make install` /
`make package`).

## License

BSD 2-Clause. Copyright (C) 2026 Michael Wyraz.
