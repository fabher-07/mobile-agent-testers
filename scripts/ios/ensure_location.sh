#!/usr/bin/env bash
# Ensure the RIDE QA app has location permission without hiding real errors.
# States:
#   already granted -> no grant command, success
#   granted         -> grant command succeeded, success
#   real error      -> grant command failed, fail with its output
set -uo pipefail
: "${UDID:?}" "${APP_ID:?}"

TCC="${TCC_DB:-$HOME/Library/Developer/CoreSimulator/Devices/$UDID/data/Library/TCC/TCC.db}"

state() {
  [ -f "$TCC" ] || return 0
  sqlite3 "$TCC" "SELECT auth_value FROM access WHERE service='kTCCServiceLocation' AND client='$APP_ID' LIMIT 1;" 2>/dev/null || true
}

before=$(state)
if [ "$before" = "2" ]; then
  echo "location permission: already granted"
  exit 0
fi

if ! output=$(xcrun simctl privacy "$UDID" grant location "$APP_ID" 2>&1); then
  case "$output" in
    *already*|*Already*)
      echo "location permission: already granted (grant command reported it)"
      exit 0
      ;;
    *)
      echo "::error::could not grant location permission: $output" >&2
      exit 1
      ;;
  esac
fi

echo "location permission: granted"

after=$(state)
if [ -n "$after" ] && [ "$after" != "2" ]; then
  echo "::error::location permission verification failed (auth_value=$after)" >&2
  exit 1
fi
if [ -z "$after" ]; then
  echo "::warning::could not read TCC state; grant command returned success" >&2
fi
