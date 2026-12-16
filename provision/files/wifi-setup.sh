#!/usr/bin/env bash
# Puts the known Wi-Fi networks into NetworkManager with priorities, so the hub tries
# Home WiFi, then Upstairs, then Garage. Called by site.yml with
# WIFI_JSON='[{"ssid":..,"psk":..,"priority":..}, ...]'.
#
# A network that already has a profile (e.g. the one Raspberry Pi Imager made) is kept and only
# its priority is updated, so the current connection isn't dropped. Its password is replaced only
# when WIFI_SET_PASSWORDS=1 (bootstrap.sh, after you typed new ones), so a password changed later
# on the host page isn't undone by the next update.
# Prints "changed" if anything changed.
set -euo pipefail
changed=0

ssid_of() { nmcli -g 802-11-wireless.ssid connection show "$1" 2>/dev/null || true; }

profile_for() {   # first wifi profile (not our hotspot) whose SSID matches
  local name type
  while IFS=: read -r name type; do
    [ "$type" = 802-11-wireless ] || continue
    [ "$name" = BuzzardSetup ] && continue
    if [ "$(ssid_of "$name")" = "$1" ]; then printf '%s' "$name"; return; fi
  done < <(nmcli -t -f NAME,TYPE connection show)
}

count=$(jq 'length' <<<"$WIFI_JSON")
for ((i = 0; i < count; i++)); do
  ssid=$(jq -r ".[$i].ssid" <<<"$WIFI_JSON")
  psk=$(jq -r ".[$i].psk // \"\"" <<<"$WIFI_JSON")
  prio=$(jq -r ".[$i].priority" <<<"$WIFI_JSON")
  name=$(profile_for "$ssid")
  if [ -n "$name" ]; then
    cur=$(nmcli -g connection.autoconnect-priority connection show "$name")
    if [ "$cur" != "$prio" ]; then
      nmcli connection modify "$name" connection.autoconnect-priority "$prio" connection.autoconnect yes
      changed=1
    fi
    if [ -n "$psk" ] && [ "${WIFI_SET_PASSWORDS:-0}" = 1 ]; then
      oldpsk=$(nmcli -s -g 802-11-wireless-security.psk connection show "$name" 2>/dev/null || true)
      if [ "$oldpsk" != "$psk" ]; then
        nmcli connection modify "$name" wifi-sec.key-mgmt wpa-psk wifi-sec.psk "$psk"
        changed=1
      fi
    fi
  elif [ -n "$psk" ]; then
    nmcli connection add type wifi con-name "$ssid" ssid "$ssid" \
      wifi-sec.key-mgmt wpa-psk wifi-sec.psk "$psk" \
      connection.autoconnect yes connection.autoconnect-priority "$prio" >/dev/null
    changed=1
  fi
done
[ "$changed" = 1 ] && echo changed || echo ok
