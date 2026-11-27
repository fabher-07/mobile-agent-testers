#!/usr/bin/env bash
# Booted simulator + downloaded app: apply the persona's UI settings, install,
# launch and warm up the app. This step has no credentials and does not start
# Claude. Authentication is a separate step.
set -uo pipefail
: "${UDID:?}" "${APP_ID:?}"

for h in ${BLOCK_HOSTS:-}; do
  if curl -s -m 6 -o /dev/null "https://$h/"; then echo "$h reachable: aborting" >&2; exit 1; fi
done

xcrun simctl ui "$UDID" appearance "${THEME:-light}"
xcrun simctl ui "$UDID" content_size "${TEXT_SIZE:-large}"
xcrun simctl location "$UDID" set "$GEO" 2>/dev/null || true

APP=$(find app -maxdepth 2 -name '*.app' -type d | head -1)
[ -n "$APP" ] || { echo "app bundle not found" >&2; exit 1; }
xcrun simctl install "$UDID" "$APP" || { echo "install failed" >&2; exit 1; }

# The bundle id inside the app wins: it often differs from the Android package.
BID=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$APP/Info.plist" 2>/dev/null || true)
if [ -n "$BID" ] && [ "$BID" != "$APP_ID" ]; then
  echo "Bundle id read from the app (differs from app_id): $BID"
  APP_ID=$BID
fi

[ -n "${GITHUB_ENV:-}" ] || { echo "GITHUB_ENV is missing" >&2; exit 1; }

# Pre-grant location so a system prompt cannot hide the authenticated screen.
# This is test setup, never proof of authentication by itself. The helper
# distinguishes already-granted, granted and real errors; it never hides them.
if ! bash scripts/ios/ensure_location.sh; then
  echo "::error::location permission setup failed; aborting prepare" >&2
  exit 1
fi

CONTAINER=$(xcrun simctl get_app_container "$UDID" "$APP_ID" data 2>/dev/null || true)
[ -n "$CONTAINER" ] || { echo "app data container not found" >&2; exit 1; }

xcrun simctl launch "$UDID" "$APP_ID" >/dev/null
sleep 8

PID=""
for _ in $(seq 1 20); do
  PID=$(xcrun simctl spawn "$UDID" launchctl list 2>/dev/null | awk -v app="$APP_ID" '$3 ~ app {print $1; exit}')
  [ -n "$PID" ] && break
  sleep 1
done
[ -n "$PID" ] || { echo "app process not found after launch" >&2; exit 1; }

{
  echo "APP_ID=$APP_ID"
  echo "RIDE_QA_UDID=$UDID"
  echo "RIDE_QA_APP_CONTAINER=$CONTAINER"
  echo "RIDE_QA_APP_PID=$PID"
} >> "$GITHUB_ENV"

# Warm-up capture; it happens before authentication, so it cannot contain
# credentials. The login step itself uses the accessibility tree, not images.
python3 scripts/ios/screen.py "$RUNNER_TEMP/warmup" 00 >/dev/null 2>&1 || true
