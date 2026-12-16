#!/usr/bin/env bash
# First-time install of Buzzard on a fresh Raspberry Pi OS Lite (64-bit, Trixie).
#
#   curl -fsSL https://raw.githubusercontent.com/jafeather/buzzard/main/provision/bootstrap.sh | sudo bash
#
# Asks for the Wi-Fi passwords once, saves them to /etc/buzzard/secrets.json
# (root only, never in git), clones the repo to /opt/buzzard/app, runs the Ansible
# playbook, logs in to Tailscale (QR code / link, no key to type), and reboots.
# Safe to run again: it keeps existing secrets unless you replace them.
set -euo pipefail

REPO="${BUZZARD_REPO:-https://github.com/jafeather/buzzard.git}"
APP=/opt/buzzard/app
ETC=/etc/buzzard
SECRETS=$ETC/secrets.json

say() { printf '\n\033[1;35m== %s\033[0m\n' "$*"; }
die() { printf '\033[1;31mError: %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || die "run with sudo"
# Prompts read from the terminal even when this script arrives through a pipe.
[ -r /dev/tty ] || die "needs an interactive terminal (ssh in, then run it)"
# shellcheck source=/dev/null
. /etc/os-release
[ "${VERSION_CODENAME:-}" = trixie ] || echo "Warning: built for Raspberry Pi OS Trixie; this is ${PRETTY_NAME:-unknown}."

ask() {         # ask VAR "prompt" [secret]
  local __v
  if [ "${3:-}" = secret ]; then read -r -s -p "$2: " __v </dev/tty; echo
  else read -r -p "$2: " __v </dev/tty; fi
  printf -v "$1" '%s' "$__v"
}

say "Packages: git, ansible, jq"
apt-get update -q
DEBIAN_FRONTEND=noninteractive apt-get install -y -q git ansible-core jq curl

mkdir -p "$ETC"
chmod 755 "$ETC"
keep=n
if [ -s "$SECRETS" ]; then
  ask keep "Secrets already saved in $SECRETS. Keep them? [Y/n]"
  case "${keep:-y}" in [Nn]*) keep=n ;; *) keep=y ;; esac
fi

ask_wifi() {    # ask_wifi NAMEVAR PSKVAR DEFAULT_SSID : network name (Enter keeps the default) + password twice
  local ssid p1 p2
  ask ssid "Network name [$3]"
  ssid=${ssid:-$3}
  while :; do
    ask p1 "Password for $ssid" secret
    if [ ${#p1} -lt 8 ]; then echo "  Wi-Fi passwords are at least 8 characters; try again."; continue; fi
    ask p2 "Same password again" secret
    [ "$p1" = "$p2" ] && break
    echo "  They didn't match; try again."
  done
  printf -v "$1" '%s' "$ssid"
  printf -v "$2" '%s' "$p1"
}

if [ "$keep" != y ]; then
  say "Wi-Fi"
  echo "The hub tries these in order, then starts its own setup hotspot. Names are case-sensitive."
  echo "More networks can be added later from the host page (Wi-Fi section)."
  ask_wifi SSID1 WIFI1 Home WiFi
  ask_wifi SSID2 WIFI2 Upstairs
  say "GitHub deploy reports (optional)"
  echo "Fine-grained token, repo jafeather/buzzard, permission 'Commit statuses: read and write'."
  ask GHTOKEN "GitHub token (Enter to skip)" secret
  HOTSPOT=$(tr -dc 'a-km-np-z2-9' </dev/urandom | head -c 10 || true)

  umask 077
  jq -n --arg s1 "$SSID1" --arg w1 "$WIFI1" --arg s2 "$SSID2" --arg w2 "$WIFI2" \
        --arg gh "$GHTOKEN" --arg hp "$HOTSPOT" '{
    wifi: [
      {ssid: $s1, psk: $w1, priority: 30},
      {ssid: $s2, psk: $w2, priority: 20}
    ],
    github_token: $gh,
    hotspot_password: $hp
  }' >"$SECRETS.new"
  mv "$SECRETS.new" "$SECRETS"
  umask 022
fi
chown root:root "$SECRETS"
chmod 600 "$SECRETS"

say "Getting the app"
if [ -d "$APP/.git" ]; then
  git -C "$APP" fetch -q origin
else
  mkdir -p /opt/buzzard
  git clone -q "$REPO" "$APP"
fi
# Approved releases live on the deploy branch (CI moves it after tests pass); main until it exists.
if git -C "$APP" rev-parse -q --verify origin/deploy >/dev/null; then BRANCH=deploy; else BRANCH=main; fi
git -C "$APP" checkout -q --detach "origin/$BRANCH"
echo "Using $BRANCH at $(git -C "$APP" log -1 --format='%h %s')"

say "Setting up the Pi (Ansible; takes a few minutes the first time)"
# New passwords typed just now replace saved ones; otherwise saved profiles keep theirs.
SETPW=false; [ "$keep" = y ] || SETPW=true
ansible-playbook -i localhost, -c local "$APP/provision/site.yml" -e "buzzard_branch=$BRANCH" -e "wifi_set_passwords=$SETPW"

say "Tailscale (remote access)"
if tailscale status --json 2>/dev/null | jq -e '.BackendState == "Running"' >/dev/null; then
  echo "Already connected as $(tailscale status --json | jq -r '.Self.DNSName')"
else
  ask TSNOW "Log this hub in to Tailscale now? You'll scan a QR code or open a link. [Y/n]"
  case "${TSNOW:-y}" in
    [Nn]*) echo "Skipped. Later, over SSH: sudo tailscale up --ssh --hostname=buzzard --qr" ;;
    *)
      echo "Scan the QR code with your phone, or open the link, and log in to approve the hub."
      echo "(Waits up to 10 minutes.)"
      if tailscale up --ssh --hostname=buzzard --qr --timeout=10m; then
        echo "Connected. In the Tailscale admin console you may want to turn off key expiry for 'buzzard'."
      else
        echo "Not connected. Later, over SSH: sudo tailscale up --ssh --hostname=buzzard --qr"
      fi ;;
  esac
fi

say "Done. Rebooting into Buzzard in 5 seconds (Ctrl-C to stay)."
sleep 5
systemctl reboot
