#!/bin/zsh
# Daily job-search run. Triggered at 08:30 by launchd (com.dailyhub.jobsearch.plist) or run manually.
set -u
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
ROOT="$HOME/DailyHub"
DATE=$(date +%F)
OUT="$ROOT/Jobs/$DATE"
LOG_DIR="$ROOT/Jobs/logs"
mkdir -p "$OUT" "$LOG_DIR"
LOG="$LOG_DIR/$DATE.log"
cd "$ROOT" || exit 1
source "$ROOT/automation/lib.sh"
acquire_lock jobs
trap release_lock EXIT INT TERM

echo "=== $(date) start ===" >> "$LOG"
START=$(date +%s)
RUN_JSON=$(mktemp -t claude-run)
python3 automation/fetch_jobs.py "$OUT" >> "$LOG" 2>&1
# Are the older "to apply" ads still open? (dashboard board; no Claude tokens)
python3 automation/check_open.py >> "$LOG" 2>&1
# Ordered "apply this week" list from the still-open ones -> Jobs/backlog.md (no Claude tokens)
BACKLOG=$(python3 automation/backlog.py 2>> "$LOG")
echo "$BACKLOG" >> "$LOG"
if [ "$(date +%u)" = "1" ] && [ -f Jobs/backlog.md ]; then  # Mondays: reminder to work through the pile
  osascript -e "display notification \"$(echo "$BACKLOG" | sed 's/^backlog: //; s/ (.*//')\" with title \"Apply this week\" subtitle \"Jobs/backlog.md\" sound name \"Glass\""
fi

PROMPT=$(sed -e "s|{{OUT_DIR}}|$OUT|g" -e "s|{{DATE}}|$DATE|g" automation/daily_prompt.md)

caffeinate -ims timeout 60m claude -p "$PROMPT" \
  --permission-mode acceptEdits \
  --allowedTools "Read" "Write" "Edit" "Glob" "Grep" "WebSearch" "WebFetch" \
     "Bash(python3:*)" "Bash(mkdir:*)" "Bash(ls:*)" "Bash(cp:*)" \
  --output-format json > "$RUN_JSON" 2>> "$LOG"
STATUS=$?
# Final message + token/cost line into the log; one row per run in Jobs/logs/usage.csv.
python3 automation/record_usage.py claude jobs-daily "$RUN_JSON" "$START" "$LOG_DIR/usage.csv" >> "$LOG" 2>&1
# Per-feature split of the same run (which step ate the tokens) -> Jobs/logs/usage_features.csv.
SID=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1])).get("session_id",""))' "$RUN_JSON" 2>/dev/null)
[ -n "$SID" ] && python3 automation/usage_breakdown.py "$SID" --run-json "$RUN_JSON" --kind jobs-daily \
  --csv "$ROOT/Jobs/logs/usage_features.csv" >> "$LOG" 2>&1
rm -f "$RUN_JSON"
echo "=== $(date) end (exit $STATUS) ===" >> "$LOG"

# Upload results to GitHub so they can be read on the phone (failure here never blocks the local result).
git_upload Jobs/ "Daily jobs $DATE: Top 5 + tailored CVs" >> "$LOG" 2>&1

if [ $STATUS -eq 0 ] && [ -f "$OUT/00_Daily_Report.md" ]; then
  osascript -e "display notification \"Top 5 jobs + tailored CVs are ready in Jobs/$DATE\" with title \"Job Search\" sound name \"Glass\""
  open "$OUT"
else
  osascript -e "display notification \"Daily run failed. See Jobs/logs/$DATE.log\" with title \"Job Search\""
fi
