#!/usr/bin/env bash
# Runs after expo prebuild, with the app directory as cwd. Installs the staging
# Firebase Android config from RIDE_QA_GOOGLE_SERVICES_JSON. The file is written
# inside the generated android/ tree: it never enters the repository.
set -euo pipefail
[ -n "${RIDE_QA_GOOGLE_SERVICES_JSON:-}" ] || {
  echo "::error::RIDE_QA_GOOGLE_SERVICES_JSON is missing"
  exit 1
}
mkdir -p android/app
printf '%s' "$RIDE_QA_GOOGLE_SERVICES_JSON" > android/app/google-services.json
python3 - <<'PY'
import json
import sys

try:
    with open("android/app/google-services.json", encoding="utf-8") as handle:
        data = json.load(handle)
except Exception:
    sys.exit("google-services.json is not valid JSON")

packages = set()
for client in data.get("client", []):
    package = (
        client.get("client_info", {})
        .get("android_client_info", {})
        .get("package_name")
    )
    if package:
        packages.add(package)

if "com.goit.taxiapp.staging" not in packages:
    sys.exit("google-services.json has no client for com.goit.taxiapp.staging")

print("Firebase staging config installed for com.goit.taxiapp.staging")
PY
