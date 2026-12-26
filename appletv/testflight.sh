#!/usr/bin/env bash
# Builds the iPhone/iPad app and the Apple TV app for release, and uploads them to TestFlight.
# Needs a Mac with Xcode (signed in to an Apple Account in the paid developer program) and XcodeGen.
#
#   BUZZARD_TEAM=<team id> ./testflight.sh --check        # build and check only; uploads nothing
#   BUZZARD_TEAM=<team id> ./testflight.sh                # build, check and upload both apps
#   BUZZARD_TEAM=<team id> ./testflight.sh ios            # or only one: ios, tv
#
# The team id is on https://developer.apple.com/account under Membership details. Don't commit it.
set -euo pipefail
cd "$(dirname "$0")"

UPLOAD=yes
APPS=()
for arg in "$@"; do
  case $arg in
    --check) UPLOAD=no ;;
    ios) APPS+=(BuzzardHost) ;;
    tv) APPS+=(BuzzardTV) ;;
    *) echo "Unknown option: $arg (use --check, ios, tv)" >&2; exit 2 ;;
  esac
done
[ ${#APPS[@]} -gt 0 ] || APPS=(BuzzardHost BuzzardTV)
: "${BUZZARD_TEAM:?set it to your paid team id}"

# With only the command line tools selected (xcode-select), use Xcode itself for this run.
XCODE=/Applications/Xcode.app/Contents/Developer
if [ -z "${DEVELOPER_DIR:-}" ] && [ -d "$XCODE" ] && ! xcodebuild -version > /dev/null 2>&1; then
  export DEVELOPER_DIR=$XCODE
fi

# Every upload needs a higher build number than the last: the time (UTC), as 20261226.2010.
BUILD="$(date -u +%Y%m%d).$((10#$(date -u +%H%M)))"

plist() { /usr/libexec/PlistBuddy -c "Print :$2" "$1" 2>/dev/null || true; }
fail() { echo "error: $*" >&2; exit 1; }

# Build and check everything first, so a problem in one app stops both uploads.
for app in "${APPS[@]}"; do
  platform=iOS; [ "$app" = BuzzardTV ] && platform=tvOS
  archive="$app/build/$app.xcarchive"
  echo "== $app: building $BUILD"
  rm -rf "$archive"
  (cd "$app" && xcodegen --quiet)
  xcodebuild -project "$app/$app.xcodeproj" -scheme "$app" -configuration Release \
    -destination "generic/platform=$platform" -archivePath "$archive" -derivedDataPath "$app/build" \
    -allowProvisioningUpdates DEVELOPMENT_TEAM="$BUZZARD_TEAM" CURRENT_PROJECT_VERSION="$BUILD" -quiet archive

  built="$archive/Products/Applications/Buzzard.app"
  [ "$(plist "$built/Info.plist" CFBundleVersion)" = "$BUILD" ] || fail "$app has the wrong build number"
  [ "$(plist "$built/Info.plist" ITSAppUsesNonExemptEncryption)" = false ] || fail "$app doesn't answer the encryption question"
  [ -f "$built/PrivacyInfo.xcprivacy" ] || fail "$app has no privacy manifest"
  echo "== $app: ready, $(plist "$built/Info.plist" CFBundleIdentifier) $(plist "$built/Info.plist" CFBundleShortVersionString) ($BUILD)"
done
[ $UPLOAD = yes ] || { echo "Checked only: nothing was uploaded."; exit 0; }

OPTIONS=$(mktemp -d)
trap 'rm -rf "$OPTIONS"' EXIT
cat > "$OPTIONS/options.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>method</key><string>app-store-connect</string>
  <key>destination</key><string>upload</string>
  <key>signingStyle</key><string>automatic</string>
  <key>teamID</key><string>$BUZZARD_TEAM</string>
  <key>manageAppVersionAndBuildNumber</key><false/>
  <key>uploadSymbols</key><true/>
</dict></plist>
PLIST
for app in "${APPS[@]}"; do
  echo "== $app: uploading"
  xcodebuild -exportArchive -archivePath "$app/build/$app.xcarchive" -exportPath "$app/build/export" \
    -exportOptionsPlist "$OPTIONS/options.plist" -allowProvisioningUpdates
done
echo "Uploaded. Apple takes a few minutes to process a build before TestFlight shows it."
