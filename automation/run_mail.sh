#!/bin/zsh
# Mail check: new mail in Mail.app -> alerts on the Daily Hub home page (Personal/mail_alerts.json).
# Triggered at 08:00 and 17:30 by launchd (com.dailyhub.mail.plist), or run manually.
set -u
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
ROOT="$HOME/DailyHub"
DATE=$(date +%F)
LOG_DIR="$ROOT/Personal/logs"
mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/mail-$DATE.log"
cd "$ROOT" || exit 1
source "$ROOT/automation/lib.sh"
acquire_lock mail
trap release_lock EXIT INT TERM

echo "=== $(date) start ===" >> "$LOG"
OUT=$(caffeinate -ims timeout 30m python3 automation/mail_scan.py "$@" 2>&1)
STATUS=$?
echo "$OUT" >> "$LOG"
echo "=== $(date) end (exit $STATUS) ===" >> "$LOG"

NEW=$(echo "$OUT" | sed -n 's/^new_alerts=//p')
if [ $STATUS -ne 0 ]; then
  osascript -e "display notification \"Mail check failed. See Personal/logs/mail-$DATE.log\" with title \"Daily Hub\""
elif [ "${NEW:-0}" -gt 0 ]; then
  osascript -e "display notification \"$NEW new mail(s) need your attention. Open Daily Hub.\" with title \"Mail check\" sound name \"Glass\""
fi
exit $STATUS
