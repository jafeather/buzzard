#!/usr/bin/env bash
# Fallback network: if the hub isn't on any network 2 minutes after boot, it starts its own
# Wi-Fi "BuzzardSetup" so phones can still join and host a game (http://10.42.0.1/host).
# The app reads /run/buzzard/hotspot.json and shows the network name and password on the TV.
#
# The password is the same on every hub, on purpose: a new hub has to be reachable from a phone
# with no TV and no cable. WPA2 needs at least 8 characters, so "buzzard" alone is too short.
# Keep it the same as HOTSPOT_PASSWORD in software/buzzard/wifi.py (a test checks).
#
# Run by buzzard-hotspot.service (oneshot, after boot). Ethernet or any Wi-Fi counts as online.
set -euo pipefail
SSID=BuzzardSetup
PASS=buzzard1
WAIT=${HOTSPOT_WAIT:-120}
INFO=/run/buzzard/hotspot.json

online() {
  grep -Eq '^(ethernet|wifi):connected$' <<<"$(nmcli -t -f TYPE,STATE device status)"
}

sleep "$WAIT"
if online; then
  rm -f "$INFO"
  echo "network is up; no hotspot needed"
  exit 0
fi

if ! grep -qx "$SSID" <<<"$(nmcli -t -f NAME connection show)"; then
  nmcli connection add type wifi ifname wlan0 con-name "$SSID" ssid "$SSID" autoconnect no \
    802-11-wireless.mode ap 802-11-wireless.band bg ipv4.method shared ipv6.method disabled \
    wifi-sec.key-mgmt wpa-psk wifi-sec.psk "$PASS" >/dev/null
else
  nmcli connection modify "$SSID" wifi-sec.psk "$PASS"
fi
nmcli connection up "$SSID"
mkdir -p /run/buzzard
jq -n --arg s "$SSID" --arg p "$PASS" '{ssid: $s, password: $p, url: "http://10.42.0.1/host"}' >"$INFO"
chmod 644 "$INFO"
echo "no network found: hotspot $SSID is up"
