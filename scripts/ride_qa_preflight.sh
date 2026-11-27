#!/usr/bin/env bash
# Fails fast before any RIDE QA build: staging identifiers, Supabase QA origin,
# anon-key JWT project, Firebase staging config, results public key and agent
# secrets. Prints only pass/fail messages, never secret values.
set -euo pipefail
ROOT=${GITHUB_WORKSPACE:-$(pwd)}
CHECKS="$ROOT/scripts/ride_qa_checks.py"
fail() { echo "::error::$*"; exit 1; }

[ "${FRAMEWORK:-}" = expo ] || [ "${FRAMEWORK:-}" = auto ] || \
  fail "RIDE QA uses expo prebuild: set framework=expo (or auto)"
[ "${APP_ID:-}" = "com.goit.taxiapp.staging" ] || \
  fail "RIDE QA requires app_id=com.goit.taxiapp.staging"
[ -z "${CUSTOM_ANDROID:-}" ] || fail "custom android_build is not used with ride_qa=true"
[ -z "${CUSTOM_IOS:-}" ] || fail "custom ios_build is not used with ride_qa=true"
[ "${APP_VARIANT:-}" = staging ] || fail "APP_VARIANT must be staging"
[ "${EXPO_PUBLIC_APP_VARIANT:-}" = staging ] || fail "EXPO_PUBLIC_APP_VARIANT must be staging"

URL=${EXPO_PUBLIC_SUPABASE_QA_URL:-}
[ -n "$URL" ] || fail "RIDE_QA_SUPABASE_URL is missing"
[ "${URL%/}" = "https://quphxcglplwpwtcxwztm.supabase.co" ] || \
  fail "RIDE_QA_SUPABASE_URL is not the authorized QA origin"
[ -z "${EXPO_PUBLIC_SUPABASE_URL:-}" ] || \
  fail "production-named EXPO_PUBLIC_SUPABASE_URL must not be set in QA"
[ -z "${EXPO_PUBLIC_SUPABASE_ANON_KEY:-}" ] || \
  fail "production-named EXPO_PUBLIC_SUPABASE_ANON_KEY must not be set in QA"

[ -n "${EXPO_PUBLIC_SUPABASE_QA_ANON_KEY:-}" ] || \
  fail "RIDE_QA_SUPABASE_ANON_KEY is missing"
printf '%s' "$EXPO_PUBLIC_SUPABASE_QA_ANON_KEY" | \
  python3 "$CHECKS" jwt-ref - || fail "RIDE_QA_SUPABASE_ANON_KEY is not a QA-project JWT"

[ -n "${EXPO_PUBLIC_GOOGLE_MAPS_API_KEY:-}" ] || \
  fail "RIDE_QA_GOOGLE_MAPS_API_KEY is missing"
[ -n "${RIDE_QA_GOOGLE_SERVICES_JSON:-}" ] || \
  fail "RIDE_QA_GOOGLE_SERVICES_JSON is missing"
printf '%s' "$RIDE_QA_GOOGLE_SERVICES_JSON" | \
  python3 "$CHECKS" google-services - || \
  fail "RIDE_QA_GOOGLE_SERVICES_JSON has no staging client"

[ -n "${ARTIFACT_PASSPHRASE:-}" ] || fail "ARTIFACT_PASSPHRASE is missing"
[ -n "${CLAUDE_CODE_OAUTH_TOKEN:-}${ANTHROPIC_API_KEY:-}" ] || \
  fail "CLAUDE_CODE_OAUTH_TOKEN or ANTHROPIC_API_KEY is missing"

[ -s "$ROOT/results_public.pem" ] || fail "results_public.pem is missing"
python3 "$CHECKS" fingerprint "$ROOT/results_public.pem" || \
  fail "results_public.pem is not the authorized QA results key"

echo "RIDE QA preflight OK"
