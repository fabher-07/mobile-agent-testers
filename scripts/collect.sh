#!/usr/bin/env bash
# Run on YOUR machine: downloads every encrypted artifact of a run and decrypts it.
# Usage: bash scripts/collect.sh <run_id> [private_key.pem] [out_dir]
# Default key: the one setup.sh created in ~/.mobile-agent-testers/, or the
# <repo>-private.pem name used by the controlled RIDE QA rotation.
set -euo pipefail
RUN=${1:?Usage: bash scripts/collect.sh <run_id> [private_key.pem] [out_dir]}
REPO=$(gh repo view --json nameWithOwner -q .nameWithOwner)
DEFAULT_KEY="$HOME/.mobile-agent-testers/${REPO//\//_}.pem"
if [ ! -f "$DEFAULT_KEY" ]; then
  ALT_KEY="$HOME/.mobile-agent-testers/${REPO##*/}-private.pem"
  [ -f "$ALT_KEY" ] && DEFAULT_KEY="$ALT_KEY"
fi
PRIV=${2:-$DEFAULT_KEY}; OUT=${3:-runs/$1}
[ -f "$PRIV" ] || { echo "Private key not found: $PRIV" >&2; exit 1; }
umask 077
mkdir -p "$OUT/enc"
gh run download "$RUN" -D "$OUT/enc"

shopt -s nullglob
keys=("$OUT"/enc/*/*.key.bin)
[ ${#keys[@]} -gt 0 ] || { echo "No encrypted results found in $OUT/enc" >&2; exit 1; }

for key in "${keys[@]}"; do
  name=$(basename "$key" .key.bin); dir=$(dirname "$key")
  if ! pass=$(openssl pkeyutl -decrypt -inkey "$PRIV" -pkeyopt rsa_padding_mode:oaep -in "$key" 2>/dev/null); then
    echo "Cannot decrypt $name with $PRIV (wrong key or corrupt artifact)" >&2
    exit 1
  fi
  mkdir -p "$OUT/$name"
  TGZ=$(mktemp); PF=$(mktemp)
  printf '%s' "$pass" > "$PF"
  if openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -in "$dir/$name.tgz.enc" \
       -out "$TGZ" -pass "file:$PF" 2>/dev/null; then
    :
  elif openssl enc -d -aes-256-cbc -pbkdf2 -iter 10000 -in "$dir/$name.tgz.enc" \
       -out "$TGZ" -pass "file:$PF" 2>/dev/null; then
    :
  else
    rm -f "$TGZ" "$PF"
    echo "Cannot decrypt $name.tgz.enc" >&2
    exit 1
  fi
  tar xzf "$TGZ" -C "$OUT/$name"
  rm -f "$TGZ" "$PF"
  python3 "$(dirname "$0")/agent_status.py" "$OUT/$name/results/agent-output.json" "$OUT/$name/results/agent-errors.txt" "$name" || true
done
python3 "$(dirname "$0")/summarize.py" "$OUT" > "$OUT/SUMMARY.md" && echo "Summary: $OUT/SUMMARY.md"
echo "How did it go? Tell us what it found, or where it got in the way: https://github.com/pierridotite/mobile-agent-testers/issues/new?template=usage-feedback.yml"
