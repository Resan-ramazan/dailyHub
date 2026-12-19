#!/usr/bin/env python3
"""Turns the "to apply" pile in Jobs/tracker.csv into a short, ordered to-do list.

    backlog.py            (run daily from run_daily.sh after check_open.py; no Claude tokens)

Reads Jobs/tracker.csv + Jobs/open_status.json (written by check_open.py) and writes Jobs/backlog.md:
  - "Apply this week": the 10 best ads that are still open, best match first; ads older than
    3 weeks get a small boost, because they are the ones most likely to close soon.
  - the rest of the open ads, and how many prepared ads closed before an application went out.
Prints one summary line (used in the Monday notification).
"""
import csv
import json
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JOBS = ROOT / "Jobs"
TOP = 10
OLD_DAYS = 21


def main():
    rows = [r for r in csv.DictReader((JOBS / "tracker.csv").open()) if r.get("status") == "to apply"]
    status = json.loads((JOBS / "open_status.json").read_text()) if (JOBS / "open_status.json").exists() else {}
    today = date.today()
    open_rows, closed = [], 0
    for r in rows:
        s = status.get(r["url"], {}).get("status", "unknown")
        if s == "closed":
            closed += 1
            continue
        try:
            age = (today - date.fromisoformat(r["date"][:10])).days
        except ValueError:
            age = 0
        rate = int(r["matching_rate"] or 0) if (r.get("matching_rate") or "").isdigit() else 0
        open_rows.append(dict(r, age=age, rate=rate, open=s, score=rate + (5 if age >= OLD_DAYS else 0)))
    newest = {}  # the same ad prepared twice (e.g. a German and an English version): list it once, newest folder
    for r in sorted(open_rows, key=lambda r: r["age"], reverse=True):
        newest[r["url"] if r["url"].startswith("http") else id(r)] = r
    open_rows = sorted(newest.values(), key=lambda r: (-r["score"], -r["age"]))

    def line(i, r):
        folder = f"Jobs/{r['date'][:10]}/{r['folder']}" if r.get("folder") else ""
        flags = [f"{r['age']} days old" + (" (may close soon)" if r["age"] >= OLD_DAYS else "")]
        if r["open"] != "open":
            flags.append("open status unknown: check the link")
        link = f"[ad]({r['url']})" if r["url"].startswith("http") else "no link"
        return f"{i}. **{r['rate']} %** {r['company']}: {r['title']} ({r['location']}) | {link} | `{folder}` | {', '.join(flags)}"

    out = [f"# Application backlog ({today.isoformat()})", "",
           f"{len(open_rows)} prepared ads are still open and waiting for an application; "
           f"{closed} closed before an application went out. CV + cover letter are ready in each folder.", "",
           f"## Apply this week (top {TOP})", ""]
    out += [line(i, r) for i, r in enumerate(open_rows[:TOP], 1)]
    if open_rows[TOP:]:
        out += ["", "## All other open ads", ""]
        out += [line(i, r) for i, r in enumerate(open_rows[TOP:], TOP + 1)]
    out += ["", "When you apply, set the row's status in Jobs/tracker.csv (or on the dashboard) to \"applied\"; "
            "ads you don't want: \"skipped\"."]
    (JOBS / "backlog.md").write_text("\n".join(out) + "\n")
    print(f"backlog: {len(open_rows)} open to-apply ads, top {min(TOP, len(open_rows))} in Jobs/backlog.md, {closed} closed "
          f"({time.strftime('%F')})")


if __name__ == "__main__":
    main()
