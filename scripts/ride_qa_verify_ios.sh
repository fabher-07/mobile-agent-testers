#!/usr/bin/env bash
# Verifies the RIDE QA Simulator .app: staging bundle id, Expo Updates disabled
# when the Info.plist exposes it, and no non-QA Supabase project or JWT.
set -euo pipefail
ROOT=${GITHUB_WORKSPACE:-$(pwd)}
TGZ=${1:-app-ios.tgz}
[ -f "$TGZ" ] || { echo "::error::tgz not found: $TGZ"; exit 1; }

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
tar xzf "$TGZ" -C "$TMP"
APP=$(find "$TMP" -maxdepth 2 -name '*.app' -type d | head -1)
[ -n "$APP" ] || { echo "::error::no .app in $TGZ"; exit 1; }

BID=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$APP/Info.plist" 2>/dev/null | tr -d '\r')
[ "$BID" = "com.goit.taxiapp.staging" ] || {
  echo "::error::bundle id is $BID, expected com.goit.taxiapp.staging"
  exit 1
}

if /usr/libexec/PlistBuddy -c 'Print :EXUpdatesEnabled' "$APP/Info.plist" >/dev/null 2>&1; then
  UPD=$(/usr/libexec/PlistBuddy -c 'Print :EXUpdatesEnabled' "$APP/Info.plist" | tr -d '\r')
  [ "$UPD" = "false" ] || {
    echo "::error::EXUpdatesEnabled=$UPD, expected false"
    exit 1
  }
fi

python3 "$ROOT/scripts/ride_qa_checks.py" scan-app "$APP"
echo "RIDE QA iOS artifact verified: $BID"
