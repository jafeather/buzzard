#!/usr/bin/env bash
# Nightly copy of saved games, players, scores and settings. Keeps the last 14.
# Run by buzzard-backup.timer as the buzzard user. SQLite files are copied with SQLite's own
# backup API, so a copy taken while the app is running is still consistent.
# The AI account for making games (chatgpt.json, ai_key.json) stays out: after a restore, connect it again.
set -euo pipefail
DATA=${BUZZARD_DATA:-/var/lib/buzzard}
OUT=$DATA/backups
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT
mkdir -p "$OUT"

tar -C "$DATA" --exclude=./backups --exclude=./logs --exclude=./tts --exclude=./chatgpt.json --exclude=./ai_key.json --exclude='*.db' --exclude='*.db-*' -cf - . | tar -C "$STAGE" -xf -
find "$DATA" -maxdepth 1 -name '*.db' -print0 | while IFS= read -r -d '' db; do
  python3 -c 'import sqlite3, sys; s = sqlite3.connect(sys.argv[1]); d = sqlite3.connect(sys.argv[2]); s.backup(d); d.close(); s.close()' \
    "$db" "$STAGE/$(basename "$db")"
done

name="buzzard-$(date +%F).tgz"
tar -C "$STAGE" -czf "$OUT/$name.part" .
mv "$OUT/$name.part" "$OUT/$name"
# shellcheck disable=SC2012  # our own dated file names
ls -1t "$OUT"/buzzard-*.tgz | tail -n +15 | xargs -r rm -f
