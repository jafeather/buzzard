#!/bin/sh
# Runs after the hub's certificate is issued or renewed (installed by provision/site.yml into
# /etc/letsencrypt/renewal-hooks/deploy/). Gives the app the public certificate (so /diag can show
# the expiry date) and reloads nginx, which picks up the new certificate without dropping a game.
set -e
lineage="${RENEWED_LINEAGE:-$1}"
[ -n "$lineage" ] || exit 0
install -d -m 0755 /etc/buzzard/tls
install -m 0644 "$lineage/cert.pem" /etc/buzzard/tls/cert.pem
systemctl reload nginx 2>/dev/null || true
