#!/usr/bin/env bash
# Simulator booted, app installed/launched and QA session authenticated by the
# separate Authenticate QA account step. This step starts the optional recording
# and hands the simulator to Claude Code; it has no QA credentials.
set -uo pipefail
: "${UDID:?}"
if [ -n "${RIDE_QA_ROLE:-}" ]; then
  [ "${RIDE_QA_AUTHENTICATED:-}" = "1" ] || {
    echo "RIDE QA session was not authenticated before the agent; stopping." >&2
    exit 1
  }
  [ "${RIDE_QA_OPERATIONAL:-}" = "1" ] || {
    echo "RIDE QA account is authenticated but not operational (state=${RIDE_QA_ROLE_STATE:-unknown}); agent not started." >&2
    exit 1
  }
  [ "$UDID" = "${RIDE_QA_UDID:-}" ] || {
    echo "RIDE simulator UDID changed before the agent; stopping." >&2
    exit 1
  }
  CONTAINER=$(xcrun simctl get_app_container "$UDID" "$APP_ID" data 2>/dev/null || true)
  [ -n "$CONTAINER" ] && [ "$CONTAINER" = "${RIDE_QA_APP_CONTAINER:-}" ] || {
    echo "RIDE installation changed before the agent; stopping." >&2
    exit 1
  }
  PID=$(xcrun simctl spawn "$UDID" launchctl list 2>/dev/null | awk -v app="$APP_ID" '$3 ~ app {print $1; exit}')
  [ -n "$PID" ] && [ "$PID" = "${RIDE_QA_APP_PID:-}" ] || {
    echo "RIDE process changed before the agent; stopping." >&2
    exit 1
  }
fi
mkdir -p "results/$PERSONA"
# Optional screen recording, kept in results/ (encrypted like the rest).
# It starts after authentication, so the login screen is never recorded.
REC=""
if [ "${RECORD_VIDEO:-false}" = true ]; then
  mkdir -p "results/$PERSONA/video"
  set -m   # own process group: a background job of a script would ignore the SIGINT that ends the file
  xcrun simctl io "$UDID" recordVideo --codec=h264 --force "results/$PERSONA/video/rec_01.mp4" > "$RUNNER_TEMP/rec.log" 2>&1 &
  REC=$!; set +m; sleep 2
fi
# The agent (another model API if llm_base_url is set)
source scripts/llm_env.sh || exit 1
TOOLS="Bash(bash scripts/ios/gesture.sh:*),Bash(python3 scripts/ios/screen.py:*),Bash(python3 scripts/ios/type.py:*),Bash(sleep:*),Bash(mkdir:*),Read,Write,Edit"
if [ -z "${RIDE_QA_ROLE:-}" ]; then
  # Generic personas keep their current shell tools.
  TOOLS="$TOOLS,Bash(ls:*),Bash(cat:*)"
fi
# For RIDE, keep the executable helpers read-only: Write/Edit remain for the
# report, but an agent cannot turn an image/type helper into a credential reader.
if [ -n "${RIDE_QA_ROLE:-}" ]; then
  chmod 555 scripts/ios/type.py scripts/ios/gesture.sh scripts/ios/screen.py
fi
PROMPT="Read $BRIEF and personas.json, then do the mission until the final report. PERSONA=$PERSONA PLATFORM=ios APP_ID=$APP_ID. Device: $DEVICE, text size ${TEXT_SIZE:-large}, theme ${THEME:-light}, language $LOCALE. The simulator is already booted and the tools find it on their own (UDID is set): use the commands of the brief directly. Report anything that does not fit this screen (cut text, off-screen buttons, under the notch or home bar, broken layout)."
if [ -n "${RIDE_QA_ROLE:-}" ]; then
  PROMPT="$PROMPT The QA session is already authenticated; do not sign in, do not create an account and do not use credentials. If the login screen appears, stop and report the lost session."
fi
claude -p "$PROMPT" \
  --model "${MODEL:-sonnet}" --max-turns 400 --output-format json \
  --allowedTools "$TOOLS" \
  > results/agent-output.json 2> results/agent-errors.txt
CODE=$?
python3 scripts/agent_status.py results/agent-output.json results/agent-errors.txt "$PERSONA" || true
if [ -n "$REC" ]; then
  kill -INT "$REC" 2>/dev/null
  for _ in $(seq 1 30); do kill -0 "$REC" 2>/dev/null || break; sleep 1; done
  cat "$RUNNER_TEMP/rec.log"; ls -l "results/$PERSONA/video"
fi
echo "Agent finished (exit $CODE), $(ls "results/$PERSONA" | wc -l) files"
