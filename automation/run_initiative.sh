#!/bin/zsh
# Weekly Initiativbewerbungen: picks the next targets from profile/initiative_targets.json,
# lets Claude research them and write CV + letter + e-mail, then saves Mail.app drafts (never sends).
# Triggered Mondays by launchd (com.dailyhub.initiative.plist) or run manually: automation/run_initiative.sh [N]
set -u
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
ROOT="$HOME/DailyHub"
DATE=$(date +%F)
OUT="$ROOT/Jobs/Initiative/$DATE"
LOG_DIR="$ROOT/Jobs/logs"
LOG="$LOG_DIR/initiative-$DATE.log"
TARGETS_FILE="$ROOT/profile/initiative_targets.json"
mkdir -p "$OUT" "$LOG_DIR"
cd "$ROOT" || exit 1
source "$ROOT/automation/lib.sh"
acquire_lock initiative
trap release_lock EXIT INT TERM

echo "=== $(date) start ===" >> "$LOG"
# Next N 'new' targets, best priority first.
TARGETS=$(python3 - "$TARGETS_FILE" "${1:-}" <<'EOF'
import json, sys
d = json.load(open(sys.argv[1]))
n = int(sys.argv[2] or d.get("per_run", 5))
todo = sorted((t for t in d["targets"] if t.get("status") == "new"), key=lambda t: t.get("priority", 9))[:n]
for t in todo:
    print(f"- {t['name']} | {t['group']} | {t['city']} | {t['website']} | {t['why_fit']}")
EOF
)
if [ -z "$TARGETS" ]; then
  echo "no new targets left; add companies to profile/initiative_targets.json" >> "$LOG"
  osascript -e 'display notification "No new targets left in initiative_targets.json" with title "Initiativbewerbung"'
  exit 0
fi
N=$(printf '%s\n' "$TARGETS" | wc -l | tr -d ' ')
echo "$TARGETS" >> "$LOG"

PROMPT=$(python3 - "$OUT" "$N" <<EOF
import sys
p = open("automation/initiative_prompt.md").read()
targets = """$TARGETS"""
print(p.replace("{{OUT_DIR}}", sys.argv[1]).replace("{{N}}", sys.argv[2]).replace("{{TARGETS}}", targets))
EOF
)

START=$(date +%s)
RUN_JSON=$(mktemp -t claude-run)
caffeinate -ims timeout 60m claude -p "$PROMPT" \
  --permission-mode acceptEdits \
  --allowedTools "Read" "Write" "Edit" "Glob" "Grep" "WebSearch" "WebFetch" \
     "Bash(python3:*)" "Bash(mkdir:*)" "Bash(ls:*)" "Bash(cp:*)" \
  --output-format json > "$RUN_JSON" 2>> "$LOG"
STATUS=$?
python3 automation/record_usage.py claude initiative "$RUN_JSON" "$START" "$LOG_DIR/usage.csv" >> "$LOG" 2>&1
SID=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1])).get("session_id",""))' "$RUN_JSON" 2>/dev/null)
[ -n "$SID" ] && python3 automation/usage_breakdown.py "$SID" --run-json "$RUN_JSON" --kind initiative \
  --csv "$LOG_DIR/usage_features.csv" >> "$LOG" 2>&1
rm -f "$RUN_JSON"

# Update the target list + Jobs/initiative.csv from the agent's result.json.
python3 - "$OUT/result.json" "$TARGETS_FILE" "$ROOT/Jobs/initiative.csv" "$DATE" >> "$LOG" 2>&1 <<'EOF'
import csv, json, os, sys
res_path, tpath, cpath, date = sys.argv[1:]
if not os.path.exists(res_path):
    sys.exit("no result.json: targets left as 'new'")
res = {r["name"]: r for r in json.load(open(res_path))}
d = json.load(open(tpath))
for t in d["targets"]:
    r = res.get(t["name"])
    if r:
        t.update(status=r.get("status", "prepared"), prepared=date, contact=r.get("contact", ""), notes=r.get("reason", ""))
json.dump(d, open(tpath + ".tmp", "w"), ensure_ascii=False, indent=1)
os.replace(tpath + ".tmp", tpath)
new = not os.path.exists(cpath)
with open(cpath, "a", newline="") as f:
    w = csv.writer(f)
    if new:
        w.writerow(["date", "company", "folder", "channel", "contact", "language", "status"])
    for r in res.values():
        if r.get("status") == "prepared":
            w.writerow([date, r["name"], r.get("folder", ""), r.get("channel", ""), r.get("contact", ""), r.get("language", ""), "prepared"])
print(f"targets updated: {len(res)}")
EOF

# Mail.app drafts (never sent): only for folders with a verified address.
python3 automation/make_drafts.py "$OUT" >> "$LOG" 2>&1
echo "=== $(date) end (exit $STATUS) ===" >> "$LOG"

git_upload Jobs/ "Initiativbewerbungen $DATE" >> "$LOG" 2>&1

if [ $STATUS -eq 0 ] && [ -f "$OUT/result.json" ]; then
  osascript -e "display notification \"Initiativbewerbungen ready in Jobs/Initiative/$DATE (drafts in Mail)\" with title \"Initiativbewerbung\" sound name \"Glass\""
  open "$OUT"
else
  osascript -e "display notification \"Initiative run failed. See Jobs/logs/initiative-$DATE.log\" with title \"Initiativbewerbung\""
fi
