"""The owner's inbox: the machine called `buzzard-inbox` on the owner's Tailscale network (docs/deploy.md §6c).

Bug reports and system update alerts go there and nowhere else. There is no address to set up on a hub:
it asks Tailscale for a machine with that name. Every message leaves from the hub's own Tailscale
address to one inside the same Tailscale network, so it can't go out over the internet, whatever a
DNS server or proxy says; without Tailscale nothing is sent.

Standard library only: provision/files/os-update.py loads this file by its path, as root.
"""
from __future__ import annotations

import http.client
import ipaddress
import json
import subprocess

NAME = "buzzard-inbox"
PORT = 80
TOPIC = "buzzard"                                      # the ntfy topic to subscribe to
TAILSCALE = ipaddress.ip_network("100.64.0.0/10")       # the addresses Tailscale gives out

NO_TAILSCALE = "this hub isn't connected to Tailscale"
NO_INBOX = f"there's no machine called {NAME} on this hub's Tailscale network"
OFF = f"{NAME} is switched off or offline"
NO_ANSWER = f"{NAME} didn't answer"


def _status() -> dict:
    try:
        p = subprocess.run(["tailscale", "status", "--json"], capture_output=True, text=True, timeout=5,
                           stdin=subprocess.DEVNULL)
        d = json.loads(p.stdout)
        return d if isinstance(d, dict) else {}
    except (OSError, subprocess.SubprocessError, ValueError):
        return {}


def _address(node: dict) -> str:
    for ip in node.get("TailscaleIPs") or []:
        try:
            if ipaddress.ip_address(ip) in TAILSCALE:
                return ip
        except ValueError:
            pass
    return ""


def find(status: dict | None = None) -> tuple[str, str, str]:
    """(this hub's Tailscale address, the inbox's, "") or ("", "", why not)."""
    s = _status() if status is None else status
    me = _address(s.get("Self") or {})
    if s.get("BackendState") != "Running" or not me:
        return "", "", NO_TAILSCALE
    # The full name, given out by Tailscale: a machine shared from someone else's network has another
    # ending, and HostName is only what a machine calls itself.
    suffix = str(s.get("MagicDNSSuffix") or "").strip(".").lower()
    for node in (s.get("Peer") or {}).values():
        if suffix and str(node.get("DNSName") or "").strip(".").lower() == f"{NAME}.{suffix}":
            ip = _address(node)
            if not ip:
                break
            return (me, ip, "") if node.get("Online") else ("", "", OFF)
    return "", "", NO_INBOX


def send(title: str, text: str, tag: str) -> str:
    """Deliver one message. "" when it arrived, else why not (one of the sentences above)."""
    me, inbox, why = find()
    if why:
        return why
    # http.client uses no proxy and follows no redirects. Tailscale encrypts the connection.
    c = http.client.HTTPConnection(inbox, PORT, timeout=10, source_address=(me, 0))
    try:
        c.request("POST", f"/{TOPIC}", body=text.encode(), headers={"Title": title, "Tags": tag})
        return "" if c.getresponse().status < 300 else NO_ANSWER
    except (OSError, http.client.HTTPException):
        return NO_ANSWER
    finally:
        c.close()
