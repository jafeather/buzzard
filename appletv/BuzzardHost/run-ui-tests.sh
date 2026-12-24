#!/usr/bin/env bash
# Plays through the host app on an iPhone and an iPad simulator, against a hub in simulator mode
# started here. CI runs this; it also works on a Mac with Xcode, XcodeGen and the hub's Python
# packages (software/requirements.txt). Screenshots land in the folder given (default: build/shots).
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p "${1:-build/shots}"
SHOTS=$(cd "${1:-build/shots}" && pwd)
PORT=8765
DATA=$(mktemp -d)

(cd ../../software && BUZZARD_SIM=1 BUZZARD_PORT=$PORT BUZZARD_DATA="$DATA" exec python3 -m buzzard) > "$SHOTS/hub.log" 2>&1 &
HUB=$!
trap 'kill $HUB 2>/dev/null || true; rm -rf "$DATA"' EXIT
for _ in $(seq 60); do curl -sf "localhost:$PORT/api/state" > /dev/null && break; sleep 0.5; done
curl -sf "localhost:$PORT/api/state" > /dev/null || { cat "$SHOTS/hub.log"; exit 1; }

# The newest simulator of each kind.
device() {
  xcrun simctl list devices available -j | python3 -c '
import json, sys
d = json.load(sys.stdin)["devices"]
ios = sorted((k for k in d if "iOS" in k), key=lambda k: [int(x) for x in k.split("iOS-")[1].split("-")])
print(next(x["udid"] for k in reversed(ios) for x in d[k] if x["name"].startswith(sys.argv[1])))' "$1"
}

xcodegen
xcodebuild -project BuzzardHost.xcodeproj -scheme BuzzardHost -destination 'generic/platform=iOS Simulator' \
  -derivedDataPath build CODE_SIGNING_ALLOWED=NO -quiet build-for-testing
FAILED=0
for kind in "iPhone" "iPad"; do
  echo "== $kind"
  TEST_RUNNER_HUB_ADDRESS="http://localhost:$PORT" TEST_RUNNER_SHOTS_DIR="$SHOTS" \
    xcodebuild -project BuzzardHost.xcodeproj -scheme BuzzardHost -destination "id=$(device "$kind")" \
    -derivedDataPath build CODE_SIGNING_ALLOWED=NO -parallel-testing-enabled NO test-without-building || FAILED=1      # still try the other one
done
[ $FAILED = 0 ] || { echo "== the end of the hub's log"; tail -200 "$SHOTS/hub.log"; }
exit $FAILED
