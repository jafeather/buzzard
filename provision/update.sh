#!/usr/bin/env bash
# Pull-based updates. Run every 5 minutes by buzzard-update.timer (as root):
#
#   new commit on the deploy branch?  AND  no game in progress?  AND  no /etc/buzzard/hold?
#     -> check it out, run site.yml, restart the app, wait for it to answer
#        healthy   -> report "success" to GitHub (if a token is saved), reboot if boot config changed
#        unhealthy -> go back to the previous commit, re-run, restart, report "failure"
#
# Force one now and watch it:  sudo buzzard-update      Logs:  journalctl -u buzzard-update
# Retry a commit that failed:  sudo rm /var/lib/buzzard-update/failed && sudo buzzard-update
# The whole script is one function, so bash has read all of it before git changes this file.
set -euo pipefail

main() {
  # One update at a time: the system updater (files/os-update.py) holds the same lock, and after its
  # restart the check of the new system comes first.
  exec 9>/run/buzzard-update.lock
  if ! flock -n 9; then echo "a system update is running; skipping"; return 0; fi
  local up
  up=$(cut -d. -f1 /proc/uptime)
  if [ -e /var/lib/buzzard-os/pending.json ] && [ "$up" -lt 1800 ]; then
    echo "a system update is being checked; skipping"; return 0
  fi

  local APP=/opt/buzzard/app
  local FAILED=/var/lib/buzzard-update/failed
  local DEPLOYED=/var/lib/buzzard-update/deployed   # last commit fully set up (not just checked out)
  local STATE_URL=http://localhost/api/state

  if [ -e /etc/buzzard/hold ]; then echo "on hold (/etc/buzzard/hold); skipping"; return 0; fi

  echo "checking GitHub for a new version..."
  # Only ever from deploy, where CI puts what passed. If that's not there, stay on this version.
  if ! git -C "$APP" fetch -q origin +refs/heads/deploy:refs/remotes/origin/deploy; then
    echo "couldn't get the deploy branch from GitHub; staying on this version" >&2; return 1
  fi
  local cur new
  # What last finished setting up. A run killed mid-setup leaves HEAD on the new commit, so HEAD
  # alone would wrongly say "up to date".
  cur=$(cat "$DEPLOYED" 2>/dev/null || git -C "$APP" rev-parse HEAD)
  new=$(git -C "$APP" rev-parse origin/deploy)
  if [ "$cur" = "$new" ]; then echo "already up to date (${cur:0:7})"; return 0; fi
  # Don't retry a commit that already failed; the next push gets a fresh try.
  if [ "$(cat "$FAILED" 2>/dev/null)" = "$new" ]; then
    echo "skipping ${new:0:7}: it failed before (a new push gets a fresh try)"; return 0
  fi

  if playing "$STATE_URL"; then
    echo "game in progress; will update ${new:0:7} later (or after 30 idle minutes)"
    return 0
  fi

  echo "updating ${cur:0:7} -> ${new:0:7}"
  report "$new" pending "Deploying to the hub"
  local tv_before=no rc=0
  if tv_up; then tv_before=yes; fi
  setup "$new" || rc=1
  # The setup takes minutes, and someone may have started a game meanwhile. Then the app isn't
  # restarted: back to the version it's running, and all of this again once the game is over.
  if [ "$rc" = 0 ] && playing "$STATE_URL"; then
    echo "a game started during the setup; will update to ${new:0:7} later"
    git -C "$APP" checkout -q --detach "$cur"
    mkdir -p "$(dirname "$DEPLOYED")"
    echo "$cur" >"$DEPLOYED"
    report "$new" pending "Waiting for the game to end"
    return 0
  fi
  if [ "$rc" = 0 ] && restart_app && healthy && tv_still_up "$tv_before"; then
    echo "deployed ${new:0:7}"
    mkdir -p "$(dirname "$DEPLOYED")"
    echo "$new" >"$DEPLOYED"
    report "$new" success "Running on the hub"
    if [ -e /run/buzzard-reboot-required ]; then
      echo "boot settings changed; rebooting"
      systemctl reboot
    fi
    return 0
  fi

  echo "update failed; rolling back to ${cur:0:7}" >&2
  local tail_log
  tail_log=$(journalctl -u buzzard -n 15 --no-pager -o cat 2>/dev/null | tail -c 120 || true)
  { setup "$cur" && restart_app; } || true
  mkdir -p "$(dirname "$FAILED")"
  echo "$new" >"$FAILED"
  report "$new" failure "Rolled back: ${tail_log//$'\n'/ }"
  return 1
}

# Never mid-game: a game is in progress once it left the title screen and isn't finished,
# unless nobody has touched it for 30 minutes (a game left on the TV shouldn't block updates forever;
# it can be resumed on the host page).
playing() {  # playing STATE_URL
  local state
  state=$(curl -sf --max-time 5 "$1") || return 1
  jq -e '.game.started and .game.phase != "done" and ((.idle_s // 0) < 1800)' >/dev/null <<<"$state"
}

setup() {    # setup COMMIT
  git -C /opt/buzzard/app checkout -q --detach "$1" || return 1   # set -e is off inside an if
  echo "running setup for ${1:0:7} (a minute or two; each step is listed)..."
  ansible-playbook -i localhost, -c local /opt/buzzard/app/provision/site.yml
}

restart_app() {
  echo "restarting the app..."
  systemctl restart buzzard.service || return 1
  systemctl try-restart buzzard-tts.service || true
}

healthy() {  # the app answers within 30 s and stays up
  local _
  echo "waiting for the app to answer..."
  for _ in $(seq 30); do
    sleep 1
    if curl -sf --max-time 2 http://localhost/api/state >/dev/null; then
      sleep 3
      systemctl is-active -q buzzard.service && return 0
    fi
  done
  return 1
}

tv_up() {    # the TV's own browser has the game page open
  curl -sf --max-time 5 http://localhost/api/health | jq -e '.tv_connected_s > 0' >/dev/null
}

tv_still_up() {  # tv_still_up yes|no: a fresh TV browser (so it runs the new code) loads the page again
  systemctl try-restart buzzard-kiosk.service || true
  [ "$1" = yes ] || return 0      # it wasn't up before: not this release's fault
  local _
  echo "waiting for the TV screen..."
  for _ in $(seq 45); do
    sleep 2
    if tv_up; then return 0; fi
  done
  echo "the TV screen didn't come back" >&2
  return 1
}

report() {   # report COMMIT STATE DESCRIPTION  -> GitHub commit status (optional)
  local token
  token=$(jq -r '.github_token // empty' /etc/buzzard/secrets.json 2>/dev/null || true)
  [ -n "$token" ] || return 0
  curl -sf --max-time 10 -X POST \
    -H "Authorization: Bearer $token" -H "Accept: application/vnd.github+json" \
    "https://api.github.com/repos/jafeather/buzzard/statuses/$1" \
    -d "$(jq -n --arg s "$2" --arg d "${3:0:139}" '{state: $s, context: "deploy/buzzard-hub", description: $d}')" \
    >/dev/null || echo "couldn't report status to GitHub" >&2
}

main "$@"
exit $?
