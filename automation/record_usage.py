#!/usr/bin/env python3
"""Records token usage and cost of one automated run, for the economics analysis.

Claude runs:  record_usage.py claude <kind> <run.json> <start_epoch> <csv>
    <run.json> is the output of `claude -p ... --output-format json`. Prints the
    agent's final message (so the log looks like before) plus one usage line, and
    appends a row to <csv>.
Codex runs:   imported by newsletter/generate.py (codex_usage + append_row).

cost_usd is Claude Code's own list-price (API) figure. It is what the run would
cost on the API, not what the subscription charges.
"""
import csv, json, sys, time
from datetime import datetime
from pathlib import Path

FIELDS = ["date", "kind", "status", "minutes", "turns", "input", "cache_write", "cache_read",
          "output", "total_tokens", "web_searches", "cost_usd", "models"]


def append_row(csv_path, row):
    p = Path(csv_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    new = not p.exists()
    with p.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in FIELDS})


def summary_line(row):
    return (f"usage: {row['minutes']} min, {row.get('turns', '?')} turns, "
            f"{int(row['total_tokens']):,} tokens (cache read {int(row['cache_read']):,}, "
            f"output {int(row['output']):,}), {row.get('web_searches', 0)} web searches"
            + (f", ${float(row['cost_usd']):.2f} at API list price" if row.get("cost_usd") != "" else "")
            + (f" [{row['models']}]" if row.get("models") else ""))


def claude_row(kind, json_path, start):
    row = {"date": datetime.now().strftime("%F"), "kind": kind,
           "minutes": round((time.time() - start) / 60, 1)}
    try:
        d = json.loads(Path(json_path).read_text())
    except Exception:
        row.update(status="no-json", input=0, cache_write=0, cache_read=0, output=0, total_tokens=0, cost_usd="")
        return row, ""
    mu = d.get("modelUsage") or {}
    s = lambda key: sum(int(m.get(key) or 0) for m in mu.values())
    row.update(
        status=d.get("subtype") or d.get("terminal_reason") or "",
        turns=d.get("num_turns", ""),
        input=s("inputTokens"), cache_write=s("cacheCreationInputTokens"),
        cache_read=s("cacheReadInputTokens"), output=s("outputTokens"),
        web_searches=s("webSearchRequests"),
        cost_usd=round(float(d.get("total_cost_usd") or 0), 4),
        models="; ".join(f"{k} ${float(v.get('costUSD') or 0):.2f}" for k, v in mu.items()),
    )
    row["total_tokens"] = row["input"] + row["cache_write"] + row["cache_read"] + row["output"]
    return row, d.get("result") or ""


def codex_usage(since_epoch, cwd):
    """Token totals of the Codex session started after since_epoch in cwd (None if not found)."""
    sessions = Path.home() / ".codex" / "sessions"
    for f in sorted(sessions.rglob("rollout-*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True):
        if f.stat().st_mtime < since_epoch:
            break
        text = f.read_text(errors="ignore")
        if Path(cwd).name not in text[:5000]:  # match the unique temp-dir name (/var vs /private/var)
            continue
        total = None
        for line in text.splitlines():
            if '"token_count"' in line:
                try:
                    total = (json.loads(line).get("payload", {}).get("info") or {}).get("total_token_usage") or total
                except ValueError:
                    pass
        return total
    return None


if __name__ == "__main__":
    if len(sys.argv) != 6 or sys.argv[1] != "claude":
        sys.exit("usage: record_usage.py claude <kind> <run.json> <start_epoch> <csv>")
    _, _, kind, json_path, start, csv_path = sys.argv
    row, result = claude_row(kind, json_path, float(start))
    if result:
        print(result)
    append_row(csv_path, row)
    print(summary_line(row))
