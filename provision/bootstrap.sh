#!/usr/bin/env bash
# First-time install of Buzzard on a fresh Raspberry Pi OS Lite (64-bit, Trixie).
#
#   curl -fsSL https://raw.githubusercontent.com/jafeather/buzzard/main/provision/bootstrap.sh | sudo bash
#
# Asks for the Wi-Fi passwords and keys once, saves them to /etc/buzzard/secrets.json
# (root only, never in git), clones the repo to /opt/buzzard/app, runs the Ansible
# playbook, and reboots. Safe to run again: it keeps existing secrets unless you replace them.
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

if [ "$keep" != y ]; then
  say "Wi-Fi passwords (leave blank to skip a network)"
  echo "Order the hub tries: Home WiFi, then Upstairs, then Garage, then its own hotspot."
  echo "If you set Home WiFi in Raspberry Pi Imager you can leave it blank."
  ask WIFI1 "Home WiFi password" secret
  ask WIFI2 "Upstairs password" secret
  ask WIFI3 "Garage password" secret
  say "Tailscale"
  echo "Admin console -> Settings -> Keys -> Generate auth key: reusable off, pre-approved on, tag tag:buzzard."
  ask TSKEY "Tailscale auth key (blank to skip)" secret
  say "GitHub deploy reports (optional)"
  echo "Fine-grained token, repo jafeather/buzzard, permission 'Commit statuses: read and write'."
  ask GHTOKEN "GitHub token (blank to skip)" secret
  HOTSPOT=$(tr -dc 'a-km-np-z2-9' </dev/urandom | head -c 10 || true)

  umask 077
  jq -n --arg w1 "$WIFI1" --arg w2 "$WIFI2" --arg w3 "$WIFI3" --arg ts "$TSKEY" \
        --arg gh "$GHTOKEN" --arg hp "$HOTSPOT" '{
    wifi: [
      {ssid: "Home WiFi", psk: $w1, priority: 30},
      {ssid: "Upstairs",        psk: $w2, priority: 20},
      {ssid: "Garage",        psk: $w3, priority: 10}
    ],
    tailscale_authkey: $ts,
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
ansible-playbook -i localhost, -c local "$APP/provision/site.yml" -e "buzzard_branch=$BRANCH"

say "Done. Rebooting into Buzzard in 5 seconds (Ctrl-C to stay)."
sleep 5
systemctl reboot
