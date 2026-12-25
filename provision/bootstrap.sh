#!/usr/bin/env bash
# First-time install of Buzzard on a fresh Raspberry Pi OS Lite (64-bit, Trixie).
#
#   curl -fsSL https://raw.githubusercontent.com/jafeather/buzzard/main/provision/bootstrap.sh | sudo bash
#
# Wi-Fi comes from Raspberry Pi Imager (the first network) and the host page (any others), so no
# network names or passwords live here. Saves an optional GitHub token and other
# optional keys to /etc/buzzard/secrets.json (root only, never in git), clones the repo to
# /opt/buzzard/app, runs the Ansible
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

# What people type or paste for an address -> what the settings need. site.yml repairs older ones the same way.
host_only() {   # "https://S1.example.com/x" -> "s1.example.com"
  sed -E 's#^[[:space:]]*([A-Za-z]+://)?([^/?\#[:space:]:]*).*$#\2#; s#\.+$##' <<<"$1" | tr '[:upper:]' '[:lower:]'
}

ask_host() {    # ask_host VAR "prompt": a name like buzzard.example.com, or empty; asks again until it is one
  local __h
  while :; do
    ask __h "$2"
    __h=$(host_only "$__h")
    [[ -z $__h || $__h =~ ^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z][a-z0-9-]*[a-z0-9]$ ]] && break
    echo "'$__h' isn't an internet name. It looks like buzzard.example.com."
  done
  printf -v "$1" '%s' "$__h"
}

say "Packages: git, ansible and disk tools"
apt-get update -q
DEBIAN_FRONTEND=noninteractive apt-get install -y -q git ansible-core jq curl \
  rsync dosfstools fdisk e2fsprogs initramfs-tools

say "Getting the app"
if [ -d "$APP/.git" ]; then
  git -C "$APP" fetch -q origin
else
  mkdir -p /opt/buzzard
  git clone -q "$REPO" "$APP"
fi
# Approved releases live on the deploy branch (CI moves it after tests pass).
git -C "$APP" rev-parse -q --verify origin/deploy >/dev/null || die "the repository has no deploy branch (CI makes it when the tests pass)"
git -C "$APP" checkout -q --detach origin/deploy
echo "Using deploy at $(git -C "$APP" log -1 --format='%h %s')"

# Two copies of the system on the card, so a bad system update can be undone (docs/deploy.md §5b).
# Only on a new card: this can't be added to a hub that's already in use.
if [ ! -s "$SECRETS" ] && [ "${BUZZARD_ONE_COPY:-}" != 1 ]; then
  say "Dividing the card"
  rc=0
  "$APP/provision/files/buzzard-system" divide </dev/null || rc=$?
  case $rc in
    0) echo "Done: there's room for two copies of the system." ;;
    10) say "The Pi restarts now. Keep the power on. In about 5 minutes, log in again and run the same command again."
        sleep 5; systemctl reboot; exit 0 ;;
    *) die "see above. To set up without it, so that a bad system update means reinstalling the card:
  curl -fsSL https://raw.githubusercontent.com/jafeather/buzzard/main/provision/bootstrap.sh | sudo BUZZARD_ONE_COPY=1 bash" ;;
  esac
fi

MOVED=$(getent passwd "${SUDO_USER:-root}" | cut -d: -f6)/buzzard-move.tgz
if [ ! -s "$SECRETS" ] && [ -s "$MOVED" ]; then
  ask restore "Found this hub's data from its old card ($MOVED). Restore it? [Y/n]"
  case "${restore:-y}" in
    [Nn]*) ;;
    *) "$APP/provision/files/buzzard-move" restore "$MOVED" </dev/null ;;
  esac
fi

mkdir -p "$ETC"
chmod 755 "$ETC"
keep=n
if [ -s "$SECRETS" ]; then
  ask keep "Settings already saved in $SECRETS. Keep them? [Y/n]"
  case "${keep:-y}" in [Nn]*) keep=n ;; *) keep=y ;; esac
fi

if [ "$keep" != y ]; then
  say "GitHub deploy reports (optional)"
  echo "Fine-grained token, repo jafeather/buzzard, permission 'Commit statuses: read and write'."
  ask GHTOKEN "GitHub token (Enter to skip)" secret
  say "HTTPS (optional)"
  echo "A real certificate for https://<name>.<domain>, with the DNS hosted on Cloudflare."
  echo "Cloudflare token: My Profile -> API Tokens -> 'Edit zone DNS' template, plus Zone:Zone:Read."
  ask_host HTTPS_DOMAIN "Domain for all your hubs, without this hub's own name, e.g. buzzard.example.com (Enter to skip)"
  CFTOKEN=""
  HTTPS_NAME=""
  [ -n "$HTTPS_DOMAIN" ] && ask CFTOKEN "Cloudflare API token" secret
  while [ -n "$HTTPS_DOMAIN" ]; do
    ask HTTPS_NAME "Short name for this hub, unique among yours, e.g. s1 (Enter for a random one)"
    HTTPS_NAME=$(host_only "$HTTPS_NAME")
    HTTPS_NAME=${HTTPS_NAME%".$HTTPS_DOMAIN"}
    HTTPS_DOMAIN=${HTTPS_DOMAIN#"${HTTPS_NAME:-.}."}      # typed in both places
    [[ -z $HTTPS_NAME || $HTTPS_NAME =~ ^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$ ]] && break
    echo "Use only letters, digits and dashes."
  done
  [ -n "$HTTPS_DOMAIN" ] && echo "This hub's address will be https://${HTTPS_NAME:-<random>}.$HTTPS_DOMAIN"
  say "Cloud AI assistants (optional)"
  echo "Lets claude.ai, ChatGPT and phone apps write games for this hub, through your relay (docs/cloud.md)."
  ask_host RELAY "Relay address, e.g. relay.buzzard.example.com (Enter to skip)"
  RELAY=${RELAY:+https://$RELAY}
  ENROLL=""
  [ -n "$RELAY" ] && ask ENROLL "Relay enrollment token" secret

  umask 077
  jq -n --arg gh "$GHTOKEN" --arg hd "$HTTPS_DOMAIN" --arg cf "$CFTOKEN" \
        --arg hn "$HTTPS_NAME" --arg ru "$RELAY" --arg et "$ENROLL" '{
    github_token: $gh,
    https_domain: $hd,
    https_name: $hn,
    cloudflare_api_token: $cf,
    cloud_relay_url: $ru,
    cloud_enroll_token: $et
  }' >"$SECRETS.new"
  mv "$SECRETS.new" "$SECRETS"
  umask 022
fi
chown root:root "$SECRETS"
chmod 600 "$SECRETS"

say "Setting up the Pi (Ansible; takes a few minutes the first time)"
ansible-playbook -i localhost, -c local "$APP/provision/site.yml"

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

if grep -q '^Two copies' <<<"$("$APP/provision/files/buzzard-system" status)"; then
  say "Making the spare copy of the system (a few minutes)"
  "$APP/provision/files/buzzard-system" copy </dev/null ||
    echo "That didn't work, but the hub does. Later, over SSH: sudo buzzard-system copy"
fi

say "Done. Rebooting into Buzzard in 5 seconds (Ctrl-C to stay)."
sleep 5
systemctl reboot
