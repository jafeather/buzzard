#!/bin/sh
# NetworkManager: when the hub joins a network or its address changes, refresh its DNS record now
# instead of waiting for the 5-minute timer. Does nothing if HTTPS isn't set up.
case "$2" in
  up|dhcp4-change|connectivity-change) systemctl start --no-block buzzard-dns.service ;;
esac
exit 0
