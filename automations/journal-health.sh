#!/bin/bash
# Journal health for a bb script automation. Silent when every working day has
# a journal. Otherwise starts one thread that writes the missed days, oldest
# first: bb records a script's output but wakes nothing on its own.
#
# Variables, set on the automation and never in this repository:
#   VAULT  the notes vault, used as the thread's workspace so it can write there
#   MODEL  the model the thread runs on
#
# The prompt must keep the phrase in eng/adapters/base.py SCHEDULED_MARK, so that the
# thread it starts is not counted as his own work.
run="$HOME/.agents/skills/eng/run"
report="$("$run" journal health)"
days="$(printf '%s' "$report" | python3 -c 'import json, sys; print(", ".join(json.load(sys.stdin).get("missed") or []))')" || exit 1
if [ -z "$days" ]; then
  echo '{"wakeAgent": false}'
  exit 0
fi
"$run" health-tick
bb thread spawn --project "$BB_PROJECT_ID" --provider claude-code --model "$MODEL" \
  --environment "$VAULT" --permission-mode auto \
  --title "Journal back-fill: $days" \
  --prompt "Use the eng-journal skill for each of these missed days, oldest first: $days. This is a scheduled run with nobody at the keyboard: write and stamp every day listed without asking."
