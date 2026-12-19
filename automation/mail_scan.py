#!/usr/bin/env python3
"""Reads new mail in Mail.app and turns what needs the candidate's attention into alerts on the Daily Hub home page.

    mail_scan.py [--days N]     (run by automation/run_mail.sh at 08:00 and 17:30; --days only for the first run / catch-up)

1. Exports sender + subject of new INBOX messages of every Mail.app account (AppleScript, newest first).
2. Drops obvious noise in code (job alerts, newsletters, social notifications) so it costs no tokens.
3. Reads the first part of the remaining bodies and asks Claude (Haiku, one call) which ones matter:
   rejections, interview invites, requests to act (documents, forms, tests), deadlines and appointments,
   official / university / Agentur / bank mail, and anything else he should not miss.
4. Writes Personal/mail_alerts.json (read by the dashboard) and marks rejected applications in Jobs/tracker.csv.
Mail content stays on this Mac: the alert files are git-ignored.
"""
import argparse
import csv
import json
import re
import subprocess
import sys
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ALERTS = ROOT / "Personal" / "mail_alerts.json"
STATE = ROOT / "Personal" / "mail_state.json"
TRACKER = ROOT / "Jobs" / "tracker.csv"
USAGE_CSV = ROOT / "Jobs" / "logs" / "usage.csv"
HEAD_LIMIT = 400      # newest messages looked at per account and run
BODY_CHARS = 1500
MAX_BODIES = 60       # safety cap per run (each body read takes ~3 s)

NOISE_SENDER = re.compile(
    r"linkedin|stepstone|indeed|xing|glassdoor|jobmail|jobware|arbeitnow|mynejo|heyjobs|studyflix|workingstudentjobs|jooble|"
    r"kimeta|joblift|efinancialcareers|germantechjobs|medium\.com|substack|newsletter|news@|marketing@|promo|"
    r"youtube|instagram|facebook|tiktok|twitter|x\.com|pinterest|spotify|netflix|udemy|coursera|duolingo|quora|reddit|"
    r"temu|aliexpress|zalando|shein", re.I)
NOISE_SUBJECT = re.compile(
    r"neue jobs|new .{0,20}jobs|jobs für dich|job alert|jobalert|jobs? (?:matching|that match)|newsletter|webinar|"
    r"% (?:off|rabatt)|sale\b|angebot der woche|deal|unsubscribe", re.I)

EXPORT = r'''
on run argv
set acc to item 1 of argv
set lim to (item 2 of argv) as integer
tell application "Mail"
set mb to mailbox "INBOX" of account acc
set n to count of messages of mb
if n > lim then set n to lim
if n = 0 then return ""
set ids to id of messages 1 thru n of mb
set ds to date received of messages 1 thru n of mb
set ss to sender of messages 1 thru n of mb
set su to subject of messages 1 thru n of mb
end tell
set out to {}
repeat with i from 1 to count of ids
set d to item i of ds
set end of out to (item i of ids as text) & tab & ((year of d) as text) & "-" & text -2 thru -1 of ("0" & ((month of d) as integer)) & "-" & text -2 thru -1 of ("0" & (day of d)) & " " & text -2 thru -1 of ("0" & ((time of d) div 3600)) & ":" & text -2 thru -1 of ("0" & (((time of d) mod 3600) div 60)) & tab & (item i of ss) & tab & (item i of su)
end repeat
set AppleScript's text item delimiters to linefeed
return out as text
end run
'''

BODIES = r'''
on run argv
set acc to item 1 of argv
set nums to words of (item 2 of argv)
set lim to (item 3 of argv) as integer
set out to ""
tell application "Mail"
set mb to mailbox "INBOX" of account acc
repeat with k in nums
set m to message (k as integer) of mb
set c to ""
set rfc to ""
try
set c to content of m
end try
try
set rfc to message id of m
end try
if length of c > lim then set c to text 1 thru lim of c
set out to out & "@@@" & (id of m) & tab & rfc & linefeed & c & linefeed
end repeat
end tell
return out
end run
'''


def osa(script, *args, timeout=900):
    with tempfile.NamedTemporaryFile("w", suffix=".applescript", delete=False) as f:
        f.write(script)
    r = subprocess.run(["osascript", f.name, *args], capture_output=True, text=True, timeout=timeout)
    Path(f.name).unlink(missing_ok=True)
    if r.returncode:
        raise RuntimeError(r.stderr.strip()[:300])
    return r.stdout


def accounts():
    out = subprocess.run(["osascript", "-e", 'tell application "Mail" to get name of every account'],
                         capture_output=True, text=True, timeout=120).stdout.strip()
    return [a.strip() for a in out.split(",") if a.strip()]


def load(path, fallback):
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return fallback


def applied_rows():
    """Tracker rows an answer can belong to, keyed by line number (header = line 1). "to apply" rows count too:
    The candidate often applies without updating the status."""
    rows = []
    with TRACKER.open() as f:
        for n, r in enumerate(csv.DictReader(f), 2):
            if r.get("status") in ("applied", "to apply"):
                rows.append({"key": f"R{n}", "company": r["company"], "title": r["title"], "date": r["date"], "status": r["status"]})
    return rows


def mark_rejected(keys):
    if not keys:
        return 0
    lines = TRACKER.read_text().split("\n")
    done = 0
    for k in keys:
        n = int(k[1:]) if re.fullmatch(r"R\d+", k or "") else 0
        for old in (",applied", ",to apply"):
            if 1 < n <= len(lines) and lines[n - 1].endswith(old):
                lines[n - 1] = lines[n - 1][: -len(old)] + ",rejected"
                done += 1
    TRACKER.write_text("\n".join(lines))
    return done


PROMPT = """You read the candidate's new emails and pick out the ones they must not miss. They are an M.Sc. AI student
applying for Werkstudent / junior jobs in Germany and have a weekend side job. Reply with JSON ONLY:
{{"alerts": [{{"id": "<message id>", "category": "rejection|interview|action|deadline|official|other",
  "title": "<max 70 chars, who + what>", "summary": "<1-2 plain sentences>", "action": "<what they should do, or empty>",
  "due": "<YYYY-MM-DD if the mail names a date/deadline/appointment, else null>",
  "tracker": "<key Rnn of the matching application below, only for rejections and interviews, else null>"}}]}}

Make an alert for: rejections (Absage), interview or call invitations, requests to do something (send documents,
fill a form, confirm, coding test, sign, pay), deadlines and appointments, mail from authorities, the university,
Agentur für Arbeit, Ausländerbehörde, banks, insurance, landlord, and personal mail from real people that expects
an answer. Do NOT make alerts for: plain "we received your application" confirmations, newsletters, ads, job
alerts, social notifications, receipts without anything to do. When unsure whether a real person expects a reply, include it.
Write titles and summaries in English. "tracker": pick the row only if company (and role, if named) clearly match.

Applications in their tracker (status "to apply" may also have been sent already):
{rows}

New emails (id | date | from | subject, then the start of the body):
{mails}
"""


def ask_claude(prompt):
    start = int(time.time())
    r = subprocess.run(["claude", "-p", prompt, "--model", "haiku", "--tools", "", "--output-format", "json"],
                       capture_output=True, text=True, timeout=600)
    if r.returncode:
        raise RuntimeError(f"claude failed: {r.stderr.strip()[:300]}")
    run = json.loads(r.stdout)
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        f.write(r.stdout)
    subprocess.run([sys.executable, str(ROOT / "automation" / "record_usage.py"), "claude", "mail-scan", f.name, str(start), str(USAGE_CSV)],
                   capture_output=True, text=True)
    Path(f.name).unlink(missing_ok=True)
    text = run.get("result", "")
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0)).get("alerts", []) if m else []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=2, help="look back this many days when an account has no saved state")
    args = ap.parse_args()
    state = load(STATE, {})
    data = load(ALERTS, {"alerts": []})
    known = {a["id"] for a in data["alerts"]}
    since = (date.today() - timedelta(days=args.days)).isoformat()

    mails, read_plan = [], []
    for acc in accounts():
        try:
            lines = [l.split("\t") for l in osa(EXPORT, acc, str(HEAD_LIMIT)).splitlines() if l.count("\t") >= 3]
        except Exception as e:
            print(f"{acc}: export failed: {e}")
            continue
        last = int(state.get(acc, {}).get("last_id", 0))
        new, noise = [], 0
        for pos, (mid, when, sender, subject) in enumerate(lines, 1):
            if (last and int(mid) <= last) or (not last and when[:10] < since) or f"{acc}:{mid}" in known:
                continue
            if NOISE_SENDER.search(sender) or NOISE_SUBJECT.search(subject):
                noise += 1
                continue
            new.append((pos, mid, when, sender, subject))
        if lines:
            state[acc] = {"last_id": max(int(l[0]) for l in lines), "scanned": datetime.now().isoformat(timespec="seconds")}
        print(f"{acc}: {len(new)} new mails to read, {noise} skipped as noise")
        read_plan.append((acc, new[:MAX_BODIES]))

    for acc, new in read_plan:
        if not new:
            continue
        raw = osa(BODIES, acc, " ".join(str(p) for p, *_ in new), str(BODY_CHARS))
        bodies = {}
        for chunk in raw.split("@@@")[1:]:
            head, _, body = chunk.partition("\n")
            mid, _, rfc = head.partition("\t")
            bodies[mid.strip()] = (rfc.strip(), re.sub(r"\s+", " ", body).strip())
        for pos, mid, when, sender, subject in new:
            rfc, body = bodies.get(mid, ("", ""))
            mails.append({"id": f"{acc}:{mid}", "account": acc, "rfc": rfc, "date": when, "from": sender, "subject": subject, "body": body})

    found = []
    if mails:
        listing = "\n\n".join(f"{m['id']} | {m['date']} | {m['from']} | {m['subject']}\n{m['body']}" for m in mails)
        rows = "\n".join(f"{r['key']}: {r['company']} - {r['title']} ({r['status']}, {r['date']})" for r in applied_rows()) or "(none)"
        found = ask_claude(PROMPT.format(rows=rows, mails=listing))

    by_id = {m["id"]: m for m in mails}
    rejected = []
    now = datetime.now().isoformat(timespec="seconds")
    for a in found:
        m = by_id.get(a.get("id"))
        if not m or m["id"] in known:
            continue
        known.add(m["id"])  # the model sometimes lists one mail twice
        cat = a.get("category") if a.get("category") in ("rejection", "interview", "action", "deadline", "official", "other") else "other"
        if cat == "rejection" and a.get("tracker"):
            rejected.append(a["tracker"])
        data["alerts"].append({"id": m["id"], "account": m["account"], "messageId": m["rfc"], "date": m["date"], "from": m["from"],
                               "subject": m["subject"], "category": cat, "title": (a.get("title") or m["subject"])[:90],
                               "summary": a.get("summary") or "", "action": a.get("action") or "", "due": a.get("due"),
                               "tracker": a.get("tracker"), "dismissed": False, "createdAt": now})
    unmatched = [a.get("id") for a in found if a.get("id") not in by_id]
    if unmatched:
        print(f"note: {len(unmatched)} alerts named unknown ids: {unmatched[:5]}")
    marked = mark_rejected(rejected)
    # Keep the file small: drop dismissed alerts after 30 days.
    cutoff = (date.today() - timedelta(days=30)).isoformat()
    data["alerts"] = [a for a in data["alerts"] if not (a.get("dismissed") and a["date"][:10] < cutoff)]
    data["lastScan"] = now
    ALERTS.parent.mkdir(parents=True, exist_ok=True)
    ALERTS.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    STATE.write_text(json.dumps(state, indent=1))
    open_alerts = sum(not a["dismissed"] for a in data["alerts"])
    new_alerts = sum(a["createdAt"] == now for a in data["alerts"])
    print(f"new_alerts={new_alerts}")
    print(f"mail scan: {len(mails)} mails read, {len(found)} alerts, {marked} applications marked rejected, {open_alerts} open alerts")


if __name__ == "__main__":
    main()
