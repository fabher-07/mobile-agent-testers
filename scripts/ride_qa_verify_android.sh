#!/usr/bin/env bash
# Verifies the RIDE QA APK: staging package, Expo Updates disabled when the
# manifest exposes it, and no non-QA Supabase project or JWT in the bundle.
set -euo pipefail
ROOT=${GITHUB_WORKSPACE:-$(pwd)}
APK=${1:-app.apk}
[ -f "$APK" ] || { echo "::error::APK not found: $APK"; exit 1; }

AAPT2=$(ls "${ANDROID_HOME:-/usr/local/lib/android/sdk}"/build-tools/*/aapt2 2>/dev/null | sort -V | tail -1)
[ -n "$AAPT2" ] || { echo "::error::aapt2 not found"; exit 1; }

PKG=$("$AAPT2" dump packagename "$APK" | tr -d '\r')
[ "$PKG" = "com.goit.taxiapp.staging" ] || {
  echo "::error::APK package is $PKG, expected com.goit.taxiapp.staging"
  exit 1
}

UPDATES=$("$AAPT2" dump xmltree "$APK" AndroidManifest.xml 2>/dev/null | \
  grep -A2 'expo.modules.updates.ENABLED' || true)
if [ -n "$UPDATES" ]; then
  echo "$UPDATES" | grep -q '="false"' || {
    echo "::error::Expo Updates is not disabled in the APK"
    exit 1
  }
fi

python3 "$ROOT/scripts/ride_qa_checks.py" scan-apk "$APK"
echo "RIDE QA Android artifact verified: $PKG"
