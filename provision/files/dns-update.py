#!/usr/bin/env python3
"""Keep this hub's DNS name pointed at its current local IP (Cloudflare API).

The hub's name is <id>.<https_domain> (for example k7m3x9qa.buzzard.example.com). The record holds
a private LAN address, so only devices on the same network can reach it, and it follows the hub to
whatever network it's on. Run every few minutes by buzzard-dns.timer (as root); only writes to
Cloudflare when the address changed. Status for the app's /diag page: /run/buzzard/dns.json.

Settings: /etc/buzzard/secrets.json (cloudflare_api_token, https_domain), /etc/buzzard/device.json (id).
"""
import json
import socket
import sys
import time
import urllib.error
import urllib.request

API = "https://api.cloudflare.com/client/v4"
SECRETS = "/etc/buzzard/secrets.json"
DEVICE = "/etc/buzzard/device.json"
STATUS = "/run/buzzard/dns.json"
TTL = 120


def api(token, method, path, body=None):
    req = urllib.request.Request(API + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {token}",
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        try:
            data = json.load(e)
        except ValueError:
            raise RuntimeError(f"Cloudflare HTTP {e.code}") from None
    if not data.get("success"):
        msgs = "; ".join(m.get("message", "") for m in data.get("errors", [])) or "unknown error"
        raise RuntimeError(f"Cloudflare: {msgs}")
    return data["result"]


def local_ip():
    """The address this hub uses on its network (the one the default route goes out of)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))          # no packet is sent for UDP connect
        return s.getsockname()[0]
    finally:
        s.close()


def find_zone(token, domain):
    """The Cloudflare zone holding `domain`: try buzzard.example.com, then example.com."""
    labels = domain.split(".")
    for i in range(len(labels) - 1):
        name = ".".join(labels[i:])
        zones = api(token, "GET", f"/zones?name={name}")
        if zones:
            return zones[0]["id"]
    raise RuntimeError(f"no Cloudflare zone for {domain} visible to this token (needs Zone Read)")


def update(token, fqdn, domain, ip):
    """Create or fix the A record; returns 'created', 'updated' or 'unchanged'."""
    zone = find_zone(token, domain)
    recs = api(token, "GET", f"/zones/{zone}/dns_records?type=A&name={fqdn}")
    body = {"type": "A", "name": fqdn, "content": ip, "ttl": TTL, "proxied": False,
            "comment": "Buzzard hub (local address, kept current by the hub)"}
    if not recs:
        api(token, "POST", f"/zones/{zone}/dns_records", body)
        return "created"
    r = recs[0]
    if r["content"] == ip and not r.get("proxied"):
        return "unchanged"
    api(token, "PUT", f"/zones/{zone}/dns_records/{r['id']}", body)
    return "updated"


def main():
    secrets = json.load(open(SECRETS))
    token, domain = secrets.get("cloudflare_api_token"), secrets.get("https_domain")
    if not token or not domain:
        print("HTTPS not configured (cloudflare_api_token / https_domain in secrets.json)")
        return 0
    dev = json.load(open(DEVICE))
    fqdn = dev.get("fqdn") or f"{dev['id']}.{domain}"     # site.yml writes fqdn (https_name or the id)
    domain = fqdn.partition(".")[2]                         # site.yml tidied it; the secret is as typed
    if sys.argv[1:2] == ["--delete"]:                       # after a rename: drop the old name's record
        old = sys.argv[2] if len(sys.argv) > 2 else ""
        if not old.endswith("." + domain) or old == fqdn:
            print(f"not deleting {old!r}")
            return 0
        zone = find_zone(token, domain)
        for r in api(token, "GET", f"/zones/{zone}/dns_records?type=A&name={old}"):
            api(token, "DELETE", f"/zones/{zone}/dns_records/{r['id']}")
            print(f"deleted {old}")
        return 0
    status = {"name": fqdn, "at": int(time.time())}
    try:
        ip = local_ip()
        status["ip"] = ip
        if ip.startswith("10.42.0."):
            raise RuntimeError("on the hub's own hotspot; leaving the record alone")
        status["result"] = update(token, fqdn, domain, ip)
        status["ok"] = True
        if status["result"] != "unchanged":
            print(f"{fqdn} -> {ip} ({status['result']})")
    except Exception as e:  # network down, bad token, Cloudflare error
        status.update(ok=False, error=str(e))
        print(f"DNS update failed: {e}", file=sys.stderr)
    with open(STATUS + ".tmp", "w") as f:
        json.dump(status, f)
    import os
    os.chmod(STATUS + ".tmp", 0o644)
    os.replace(STATUS + ".tmp", STATUS)
    return 0 if status.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
