"""The owner's own machines on their Tailscale network, found by name: `buzzard-inbox` (docs/deploy.md §6c)
and `buzzard-voice`, which makes read-aloud audio (docs/read-aloud.md, used by tts.py).

Bug reports and system update alerts go to the inbox and nowhere else. There is no address to set up on a hub:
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
VOICE = "buzzard-voice"
PORT = 80
TOPIC = "buzzard"                                      # the ntfy topic to subscribe to
TAILSCALE = ipaddress.ip_network("100.64.0.0/10")       # the addresses Tailscale gives out

NO_TAILSCALE = "this hub isn't connected to Tailscale"
_NONE = "there's no machine called {} on this hub's Tailscale network"
_OFF = "{} is switched off or offline"
NO_INBOX, OFF = _NONE.format(NAME), _OFF.format(NAME)
NO_ANSWER = f"{NAME} didn't answer"


def off(name: str) -> str:
    """What find() says about a machine that's on the network but not running."""
    return _OFF.format(name)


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


def find(status: dict | None = None, name: str = NAME) -> tuple[str, str, str]:
    """(this hub's Tailscale address, that machine's (default: the inbox), "") or ("", "", why not)."""
    s = _status() if status is None else status
    me = _address(s.get("Self") or {})
    if s.get("BackendState") != "Running" or not me:
        return "", "", NO_TAILSCALE
    # The full name, given out by Tailscale: a machine shared from someone else's network has another
    # ending, and HostName is only what a machine calls itself.
    suffix = str(s.get("MagicDNSSuffix") or "").strip(".").lower()
    for node in (s.get("Peer") or {}).values():
        if suffix and str(node.get("DNSName") or "").strip(".").lower() == f"{name}.{suffix}":
            ip = _address(node)
            if not ip:
                break
            return (me, ip, "") if node.get("Online") else ("", "", off(name))
    return "", "", _NONE.format(name)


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
