#!/usr/bin/env python3
"""Checks whether the ads behind every "to apply" row in Jobs/tracker.csv are still open.

    check_open.py            (run daily from run_daily.sh; no Claude tokens)

Writes Jobs/open_status.json: {url: {"status": "open" | "closed" | "unknown", "checked": "YYYY-MM-DD"}}.
The dashboard's application board keeps old "to apply" cards visible while their ad is
open, and folds the closed ones away.
"""
import csv, json, re, sys, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "automation"))
import fetch_jobs as F  # noqa: E402  (reuses its link check: dead phrases, join.com status, 429 retry)

OUT = ROOT / "Jobs" / "open_status.json"
UA = {"User-Agent": "Mozilla/5.0", "Accept": "application/json", "Content-Type": "application/json"}


def workday(url):
    """Workday pages are JavaScript-only: look the requisition id up in the site's search API."""
    m = re.match(r"https://(([^./]+)\.[^/]+)/(?:[a-z]{2}-[A-Z]{2}/)?([^/]+)/job/.*_(\w+?)(?:-\d+)?(?:\?.*)?$", url)
    if not m:
        return "unknown"
    host, tenant, site, req = m.groups()
    body = json.dumps({"appliedFacets": {}, "limit": 5, "offset": 0, "searchText": req}).encode()
    try:
        r = urllib.request.urlopen(urllib.request.Request(f"https://{host}/wday/cxs/{tenant}/{site}/jobs", data=body, headers=UA), timeout=25)
        return "open" if json.load(r).get("total", 0) > 0 else "closed"
    except Exception:
        return "unknown"


def check(row):
    url = row["url"]
    if not url.startswith("http"):
        return url, "unknown"
    if "myworkdayjobs.com" in url:
        return url, workday(url)
    if url.lower().endswith(".pdf"):  # institute postings are often just a PDF: open while it is online
        try:
            urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=25)
            return url, "open"
        except urllib.error.HTTPError as e:
            return url, "closed" if e.code in (404, 410) else "unknown"
        except Exception:
            return url, "unknown"
    c = F.check_link({"url": url, "source": "tracker", "title": row["title"]})
    return url, {"live": "open", "dead": "closed"}.get(c.get("link_check"), "unknown")


def main():
    rows = [r for r in csv.DictReader((ROOT / "Jobs" / "tracker.csv").open()) if r.get("status") == "to apply"]
    old = json.loads(OUT.read_text()) if OUT.exists() else {}
    today = time.strftime("%F")
    # A closed ad stays closed: don't re-check it.
    todo = [r for r in rows if old.get(r["url"], {}).get("status") != "closed"]
    with ThreadPoolExecutor(4) as ex:
        for url, status in ex.map(check, todo):
            if status == "unknown" and old.get(url, {}).get("status") == "open":
                continue  # one failed fetch doesn't erase an earlier "open"
            old[url] = {"status": status, "checked": today}
    keep = {r["url"] for r in rows}
    data = {u: v for u, v in old.items() if u in keep}
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    n = lambda s: sum(v["status"] == s for v in data.values())
    print(f"open check: {len(todo)} to-apply ads checked: {n('open')} open, {n('closed')} closed, {n('unknown')} unknown")


if __name__ == "__main__":
    main()
