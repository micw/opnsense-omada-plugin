#!/usr/local/bin/python3
#
# Copyright (C) 2026 Michael Wyraz <michael@wyraz.de>
# All rights reserved.
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions are met:
#
# 1. Redistributions of source code must retain the above copyright notice,
#    this list of conditions and the following disclaimer.
#
# 2. Redistributions in binary form must reproduce the above copyright
#    notice, this list of conditions and the following disclaimer in the
#    documentation and/or other materials provided with the distribution.
#
# THIS SOFTWARE IS PROVIDED ``AS IS'' AND ANY EXPRESS OR IMPLIED WARRANTIES,
# INCLUDING, BUT NOT LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY
# AND FITNESS FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE
# AUTHOR BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY,
# OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
# SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
# INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
# CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
# ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
# POSSIBILITY OF SUCH DAMAGE.
#
"""
Omada Open API helper for the OPNsense plugin.

Usage:
    omada_cli.py probe <url> <verify_tls>   # test controller, discover omadacId
    omada_cli.py sites                       # list sites (reads saved config)
    omada_cli.py sync                        # push host names to the controller
    omada_cli.py overview                    # dashboard widget summary

Always prints a single JSON object to stdout:
    {"status": "ok", ...}      on success
    {"status": "error", "message": "..."}   on failure

Kept dependency-free (stdlib urllib) so it runs on a stock OPNsense box.
"""

import json
import os
import re
import socket
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET


def _ctx(verify_tls):
    ctx = ssl.create_default_context()
    if not verify_tls:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _http(method, url, verify_tls, headers=None, body=None):
    data = None
    headers = dict(headers or {})
    if body is not None:
        data = json.dumps(body).encode()
        headers.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    with urllib.request.urlopen(req, timeout=20, context=_ctx(verify_tls)) as resp:
        return json.loads(resp.read().decode())


def _base(url):
    # Accept a bare IP/host without scheme; assume http and let a redirect
    # upgrade it to https (probe reports the corrected base URL back).
    u = url.strip()
    if u and "://" not in u:
        u = "http://" + u
    return u.rstrip("/")


def _origin(url):
    """scheme://host[:port] without any path."""
    sp = urllib.parse.urlsplit(url)
    return "%s://%s" % (sp.scheme, sp.netloc)


def _redirect_location(url, verify_tls):
    """Return the Location header of url without following the redirect."""
    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    opener = urllib.request.build_opener(
        _NoRedirect, urllib.request.HTTPSHandler(context=_ctx(verify_tls)))
    try:
        with opener.open(url, timeout=15) as resp:
            return resp.headers.get("Location")
    except urllib.error.HTTPError as exc:
        return exc.headers.get("Location")
    except Exception:  # noqa: BLE001
        return None


def _info_ok(base, verify_tls):
    """GET base/api/info, return (final_origin, result) or None."""
    try:
        with urllib.request.urlopen(base + "/api/info", timeout=15,
                                    context=_ctx(verify_tls)) as resp:
            final = resp.geturl()
            data = json.loads(resp.read().decode())
        if data.get("errorCode") in (0, None):
            return _origin(final), data.get("result", data)
    except Exception:  # noqa: BLE001
        pass
    return None


def probe(url, verify_tls):
    start = _origin(_base(url))
    hit = _info_ok(start, verify_tls)
    if hit is None:
        return {"status": "error",
                "message": "controller did not answer at %s/api/info" % start}
    base_url, result = hit

    # The controller is reachable, but auth (POST) only works over the canonical
    # https URL. Discover it: ask the web root where it redirects to, and as a
    # fallback try the default https port 8043.
    if base_url.startswith("http://"):
        loc = _redirect_location(base_url + "/", verify_tls)
        if loc:
            lp = urllib.parse.urlsplit(loc)
            if lp.scheme == "https" and lp.netloc:
                base_url = "https://" + lp.netloc
        if base_url.startswith("http://"):
            host = urllib.parse.urlsplit(base_url).hostname
            cand = "https://%s:8043" % host
            if _info_ok(cand, verify_tls) is not None:
                base_url = cand

    return {
        "status": "ok",
        "base_url": base_url,
        "redirected": base_url != _base(url),
        "omadac_id": result.get("omadacId", ""),
        "controller_version": result.get("controllerVer", ""),
        "controller_type": result.get("type", ""),
    }


TOKEN_CACHE = "/tmp/omada_token.json"


def _token(url, omadac_id, client_id, client_secret, verify_tls):
    # reuse a cached access token while it is still valid (each CLI run is a
    # fresh process, so this avoids re-authenticating on every invocation)
    cache_key = "%s|%s|%s" % (_base(url), omadac_id, client_id)
    now = int(time.time())
    try:
        with open(TOKEN_CACHE) as fh:
            cached = json.load(fh)
        if cached.get("key") == cache_key and cached.get("exp", 0) > now + 30:
            return cached["token"]
    except Exception:  # noqa: BLE001 - any cache problem -> just re-auth
        pass

    endpoint = (_base(url) + "/openapi/authorize/token?"
                + urllib.parse.urlencode({"grant_type": "client_credentials"}))
    body = {"omadacId": omadac_id, "client_id": client_id, "client_secret": client_secret}
    res = _http("POST", endpoint, verify_tls, body=body)
    if res.get("errorCode") not in (0, None):
        raise RuntimeError("auth failed: errorCode %s (%s)"
                           % (res.get("errorCode"), res.get("msg")))
    result = res.get("result", {})
    token = result.get("accessToken")
    if not token:
        raise RuntimeError("auth response did not contain an accessToken")
    try:
        expires_in = int(result.get("expiresIn") or 7200)
        fd = os.open(TOKEN_CACHE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            json.dump({"key": cache_key, "token": token, "exp": now + expires_in}, fh)
    except Exception:  # noqa: BLE001 - caching is best effort
        pass
    return token


def sites():
    """List sites using the saved configuration (no credentials on argv)."""
    cfg = _read_config()
    required = ("controller_url", "omadac_id", "client_id", "client_secret")
    if not all(cfg.get(k) for k in required):
        return {"status": "error", "message": "incomplete configuration"}
    verify = cfg.get("verify_tls") == "1"
    base = _base(cfg["controller_url"])
    omadac_id = cfg["omadac_id"]
    token = _token(base, omadac_id, cfg["client_id"], cfg["client_secret"], verify)
    query = urllib.parse.urlencode({"page": 1, "pageSize": 1000})
    endpoint = base + "/openapi/v1/%s/sites?%s" % (urllib.parse.quote(omadac_id), query)
    res = _http("GET", endpoint, verify, headers={"Authorization": "AccessToken=" + token})
    if res.get("errorCode") not in (0, None):
        return {"status": "error", "message": "site list failed: errorCode %s (%s)"
                % (res.get("errorCode"), res.get("msg"))}
    data = res.get("result", {}).get("data", [])
    return {"status": "ok",
            "sites": [{"id": s.get("siteId"), "name": s.get("name")} for s in data]}


CONFIG_PATH = "/conf/config.xml"
LEASE_PATH = "/var/db/dnsmasq.leases"


def _read_config():
    node = ET.parse(CONFIG_PATH).getroot().find("OPNsense/Omada/general")
    cfg = {}
    if node is not None:
        for child in node:
            cfg[child.tag] = (child.text or "").strip()
    return cfg


def _norm_mac(mac):
    """Normalise to Omada style: uppercase, hyphen separated, zero-padded octets."""
    parts = re.split(r"[:\-.]", mac.strip())
    if len(parts) == 6 and all(parts):
        return "-".join(p.upper().rjust(2, "0") for p in parts)
    return mac.strip().upper().replace(":", "-")


def _read_leases():
    """dnsmasq leases '<expiry> <mac> <ip> <hostname> <clientid>' -> (mac,name,ip)."""
    out = []
    try:
        with open(LEASE_PATH) as fh:
            for line in fh:
                parts = line.split()
                if len(parts) >= 4:
                    name = "" if parts[3] == "*" else parts[3]
                    out.append((_norm_mac(parts[1]), name, parts[2]))
    except FileNotFoundError:
        pass
    return out


def _config_root():
    try:
        return ET.parse(CONFIG_PATH).getroot()
    except Exception:  # noqa: BLE001
        return None


def _read_dnsmasq_hosts(root):
    """dnsmasq host entries (opnsense/dnsmasq/hosts) -> (name, ip, hwaddr).

    One list serves both purposes: entries with a hwaddr are DHCP reservations,
    entries without are DNS-only overrides (MAC resolved later via ARP).
    """
    out = []
    if root is None:
        return out
    dnsmasq = root.find("dnsmasq")
    if dnsmasq is None:
        return out
    for h in dnsmasq.findall("hosts"):
        if (h.findtext("ignore") or "0") == "1":
            continue
        name = (h.findtext("host") or "").strip()
        ip = (h.findtext("ip") or "").strip()
        hwaddr = (h.findtext("hwaddr") or "").strip()
        if name and (ip or hwaddr):
            out.append((name, ip, hwaddr))
    return out


def _read_arp():
    """`arp -an` -> (ip->mac dict, set of permanent/local-interface macs)."""
    ip_to_mac, permanent = {}, set()
    try:
        out = subprocess.run(["/usr/sbin/arp", "-an"], capture_output=True,
                             text=True, timeout=15).stdout
    except Exception:  # noqa: BLE001
        return ip_to_mac, permanent
    for line in out.splitlines():
        m = re.search(r"\(([\d.]+)\) at ([0-9a-fA-F:]+) on (\S+)(.*)", line)
        if not m or "incomplete" in line:
            continue
        mac = _norm_mac(m.group(2))
        ip_to_mac[m.group(1)] = mac
        if "permanent" in m.group(4):
            permanent.add(mac)
    return ip_to_mac, permanent


def _collect_hosts():
    """Merge all sources into {mac: {'name','ip'}}. Later sources overwrite."""
    root = _config_root()
    ip_to_mac, permanent = _read_arp()
    hosts = {}

    # lowest priority: active dnsmasq leases (auto hostnames the device announced)
    for mac, name, ip in _read_leases():
        if name:
            hosts[mac] = {"name": name, "ip": ip}

    # dnsmasq host entries (user-managed intent): reservations carry a hwaddr,
    # DNS-only overrides have just an IP and are resolved to a MAC via ARP
    for name, ip, hwaddr in _read_dnsmasq_hosts(root):
        if hwaddr:
            hosts[_norm_mac(hwaddr)] = {"name": name, "ip": ip}
        elif ip:
            mac = ip_to_mac.get(ip)
            if mac:
                hosts[mac] = {"name": name, "ip": ip}

    # highest priority: the firewall's own interfaces (permanent ARP) -> hostname
    fw_name = socket.gethostname().split(".")[0] or "fw"
    ip_by_mac = {mac: ip for ip, mac in ip_to_mac.items()}
    for mac in permanent:
        hosts[mac] = {"name": fw_name, "ip": ip_by_mac.get(mac, "")}

    return hosts


def _get_clients(base, omadac_id, site_id, token, verify_tls):
    clients = {}
    page = 1
    auth = {"Authorization": "AccessToken=" + token}
    while True:
        q = urllib.parse.urlencode({"page": page, "pageSize": 1000})
        url = base + "/openapi/v1/%s/sites/%s/clients?%s" % (
            urllib.parse.quote(omadac_id), urllib.parse.quote(site_id), q)
        res = _http("GET", url, verify_tls, headers=auth)
        if res.get("errorCode") not in (0, None):
            raise RuntimeError("client list failed: %s" % res.get("msg"))
        result = res.get("result", {})
        rows = result.get("data", []) or []
        for c in rows:
            clients[_norm_mac(c.get("mac", ""))] = c
        if not rows or page * 1000 >= result.get("totalRows", 0):
            break
        page += 1
    return clients


def _set_name(base, omadac_id, site_id, mac, token, verify_tls, name):
    url = base + "/openapi/v1/%s/sites/%s/clients/%s/name" % (
        urllib.parse.quote(omadac_id), urllib.parse.quote(site_id), urllib.parse.quote(mac))
    res = _http("PATCH", url, verify_tls,
                headers={"Authorization": "AccessToken=" + token}, body={"name": name})
    if res.get("errorCode") not in (0, None):
        raise RuntimeError(res.get("msg") or ("errorCode %s" % res.get("errorCode")))


def sync():
    cfg = _read_config()
    if cfg.get("enabled") != "1":
        return {"status": "ok", "message": "integration disabled", "names": 0, "ips": 0}
    required = ("controller_url", "omadac_id", "site_id", "client_id", "client_secret")
    if not all(cfg.get(k) for k in required):
        return {"status": "error", "message": "incomplete configuration"}
    if cfg.get("sync_hostnames") != "1":
        return {"status": "ok", "message": "hostname sync disabled",
                "names_found": 0, "names_updated": 0}

    verify = cfg.get("verify_tls") == "1"
    base = _base(cfg["controller_url"])
    omadac_id, site_id = cfg["omadac_id"], cfg["site_id"]
    token = _token(base, omadac_id, cfg["client_id"], cfg["client_secret"], verify)
    clients = _get_clients(base, omadac_id, site_id, token, verify)
    hosts = _collect_hosts()

    # "found" = matched Omada clients we manage a name for, "updated" = changed
    names_found = names_updated = errors = 0
    details = []
    for mac, info in hosts.items():
        client = clients.get(mac)
        if client is None or not info["name"]:
            continue
        names_found += 1
        if (client.get("name") or "") != info["name"]:
            try:
                _set_name(base, omadac_id, site_id, mac, token, verify, info["name"])
                names_updated += 1
            except Exception as exc:  # noqa: BLE001
                errors += 1
                details.append("name %s: %s" % (mac, exc))

    return {"status": "ok",
            "names_found": names_found, "names_updated": names_updated,
            "errors": errors, "details": details[:20]}


def overview():
    """Site summary for the dashboard widget: device counts + client total."""
    cfg = _read_config()
    required = ("controller_url", "omadac_id", "site_id", "client_id", "client_secret")
    if not all(cfg.get(k) for k in required):
        return {"status": "error", "message": "incomplete configuration"}
    verify = cfg.get("verify_tls") == "1"
    base = _base(cfg["controller_url"])
    omadac_id, site_id = cfg["omadac_id"], cfg["site_id"]
    token = _token(base, omadac_id, cfg["client_id"], cfg["client_secret"], verify)
    auth = {"Authorization": "AccessToken=" + token}

    devices = {t: {"online": 0, "total": 0} for t in ("ap", "switch", "gateway")}
    res = _http("GET", base + "/openapi/v1/%s/sites/%s/devices?page=1&pageSize=1000"
                % (urllib.parse.quote(omadac_id), urllib.parse.quote(site_id)),
                verify, headers=auth)
    for dev in (res.get("result") or {}).get("data", []):
        bucket = devices.get(dev.get("type"))
        if bucket is not None:
            bucket["total"] += 1
            if dev.get("status") == 1:
                bucket["online"] += 1

    # lightweight client count via totalRows (pageSize=1)
    cr = _http("GET", base + "/openapi/v1/%s/sites/%s/clients?page=1&pageSize=1"
               % (urllib.parse.quote(omadac_id), urllib.parse.quote(site_id)),
               verify, headers=auth)
    clients = (cr.get("result") or {}).get("totalRows", 0)

    return {"status": "ok", "site": cfg.get("site_name", ""),
            "controller_url": base, "devices": devices, "clients": clients}


def main(argv):
    try:
        cmd = argv[1] if len(argv) > 1 else ""
        if cmd == "probe":
            url, verify = argv[2], argv[3] == "1"
            return probe(url, verify)
        if cmd == "sites":
            return sites()
        if cmd == "sync":
            return sync()
        if cmd == "overview":
            return overview()
        return {"status": "error", "message": "unknown command '%s'" % cmd}
    except urllib.error.HTTPError as exc:
        return {"status": "error", "message": "HTTP %s %s" % (exc.code, exc.reason)}
    except urllib.error.URLError as exc:
        return {"status": "error", "message": "connection error: %s" % exc.reason}
    except (IndexError, ValueError) as exc:
        return {"status": "error", "message": "bad arguments: %s" % exc}
    except Exception as exc:  # noqa: BLE001 - surface anything to the UI
        return {"status": "error", "message": str(exc)}


if __name__ == "__main__":
    print(json.dumps(main(sys.argv)))
