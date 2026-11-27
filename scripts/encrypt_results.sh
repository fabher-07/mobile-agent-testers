#!/usr/bin/env bash
# Encrypts results/ with results_public.pem (RSA-OAEP wraps a random AES key).
# The repo is public: only the holder of the private key can read the output.
set -euo pipefail
NAME=${1:-results}
umask 077
mkdir -p results results.enc
tar czf results.tgz results
KEY=$(openssl rand -hex 32)
echo "::add-mask::$KEY"
PASSFILE=$(mktemp)
trap 'rm -f "$PASSFILE" results.tgz' EXIT
printf '%s' "$KEY" > "$PASSFILE"
openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -in results.tgz \
  -out "results.enc/$NAME.tgz.enc" -pass "file:$PASSFILE"
printf '%s' "$KEY" | openssl pkeyutl -encrypt -pubin -inkey results_public.pem \
  -pkeyopt rsa_padding_mode:oaep -out "results.enc/$NAME.key.bin"
