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
  local APP=/opt/buzzard/app
  local FAILED=/var/lib/buzzard-update/failed
  local DEPLOYED=/var/lib/buzzard-update/deployed   # last commit fully set up (not just checked out)
  local STATE_URL=http://localhost/api/state
  local branch="${BUZZARD_BRANCH:-deploy}"

  if [ -e /etc/buzzard/hold ]; then echo "on hold (/etc/buzzard/hold); skipping"; return 0; fi

  echo "checking GitHub for a new version..."
  git -C "$APP" fetch -q origin
  git -C "$APP" rev-parse -q --verify "origin/$branch" >/dev/null || branch=main
  local cur new
  # What last finished setting up. A run killed mid-setup leaves HEAD on the new commit, so HEAD
  # alone would wrongly say "up to date".
  cur=$(cat "$DEPLOYED" 2>/dev/null || git -C "$APP" rev-parse HEAD)
  new=$(git -C "$APP" rev-parse "origin/$branch")
  if [ "$cur" = "$new" ]; then echo "already up to date (${cur:0:7})"; return 0; fi
  # Don't retry a commit that already failed; the next push gets a fresh try.
  if [ "$(cat "$FAILED" 2>/dev/null)" = "$new" ]; then
    echo "skipping ${new:0:7}: it failed before (a new push gets a fresh try)"; return 0
  fi

  # Never mid-game: a game is in progress once it left the title screen and isn't finished,
  # unless nobody has touched it for 30 minutes (a game left on the TV shouldn't block updates forever).
  local state
  if state=$(curl -sf --max-time 5 "$STATE_URL"); then
    if jq -e '.game.started and .game.phase != "done" and ((.idle_s // 0) < 1800)' >/dev/null <<<"$state"; then
      echo "game in progress; will update ${new:0:7} later (or after 30 idle minutes)"
      return 0
    fi
  fi

  echo "updating ${cur:0:7} -> ${new:0:7} ($branch)"
  report "$new" pending "Deploying to the hub"
  if deploy "$new" "$branch" && healthy; then
    echo "deployed ${new:0:7}"
    mkdir -p "$(dirname "$DEPLOYED")"
    echo "$new" >"$DEPLOYED"
    report "$new" success "Running on the hub"
    # A fresh TV browser, so the screen runs the new code (pages also reload by themselves).
    systemctl try-restart buzzard-kiosk.service || true
    if [ -e /run/buzzard-reboot-required ]; then
      echo "boot settings changed; rebooting"
      systemctl reboot
    fi
    return 0
  fi

  echo "update failed; rolling back to ${cur:0:7}" >&2
  local tail_log
  tail_log=$(journalctl -u buzzard -n 15 --no-pager -o cat 2>/dev/null | tail -c 120 || true)
  deploy "$cur" "$branch" || true
  mkdir -p "$(dirname "$FAILED")"
  echo "$new" >"$FAILED"
  report "$new" failure "Rolled back: ${tail_log//$'\n'/ }"
  return 1
}

deploy() {   # deploy COMMIT BRANCH
  git -C /opt/buzzard/app checkout -q --detach "$1"
  echo "running setup for ${1:0:7} (a minute or two; each step is listed)..."
  ansible-playbook -i localhost, -c local /opt/buzzard/app/provision/site.yml -e "buzzard_branch=$2" \
    && echo "restarting the app..." && systemctl restart buzzard.service \
    && { systemctl try-restart buzzard-tts.service || true; }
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
