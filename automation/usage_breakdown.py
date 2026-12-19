#!/usr/bin/env python3
"""Splits the token use and cost of one Claude run by feature (pipeline step).

    usage_breakdown.py <session_id | transcript.jsonl> [--run-json run.json] [--csv out.csv] [--kind jobs-daily]

Reads Claude Code's own transcript (~/.claude/projects/<repo>/<session>.jsonl plus
its subagents/ folder). Every API call is assigned to the feature the call was
working on, judged by the tools it called and the files they touched. A call that
does two things is split evenly between them.

Cost per call uses relative API price weights (input 1, cache write 1.25 / 2 for the
1-hour cache, cache read 0.1, output 5). If the run's JSON (`claude -p
--output-format json`) is given, each model's weights are scaled to the exact
dollar cost Claude Code reported for that model, so the features add up to the
real total. Without it, only the % shares are exact.

It also lists the "context baggage": large tool results that stay in the
conversation and are re-read (from cache) on every later call.
"""
import argparse, csv, json, re, sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

PROJECT_DIR = Path.home() / ".claude" / "projects" / "-Users-YOUR_USER-DailyHub"

# (feature, regex) matched against the tool call's description + file path + command.
# First match wins. Order matters: specific output steps before the broad research steps.
RULES = [
    ("Bookkeeping (tracker/seen)", r"(?i)append.*(tracker|seen)|update tracker|bookkeeping|tracker rows and seen"),
    ("Cover letters", r"(?i)cover.?letter|\\bletters?\\b|Anschreiben"),
    ("CV tailoring", r"(?i)\\bCVs?\\b|CV_[A-Z]|build_cv|gen_cv|cvb\\d"),
    ("PDF render + page check", r"(?i)render|\\bpdfs?\\b|count .*pages|pages\\.py"),
    ("job_posting.md + folders", r"(?i)job_posting|job folders|create the .*folders"),
    ("Daily report", r"(?i)00_Daily_Report|daily report|\\breport\\b"),
    ("Dedup vs tracker/seen", r"(?i)tracker|seen|new vs|already|history|prior mentions|chk\\.py"),
    ("Extra sources (BA API, careers, ATS)", r"(?i)arbeitsagentur|\\bBA\\b|\\bba\\d?\\.py|bad\\.py|workday|airbus\\.py|"
        r"\\bATS\\b|ats\\.py|feeds?\\b|career|personio|erecruitment|probe|startup|corp\\.py|search .* (for|portal)|"
        r"list .* (jobs|positions|links)|extract .* links|arbeitsagentur-api"),
    ("Verify links + read postings", r"(?i)verif|fetch|original|posting|requirements|qualifications|resolve|trace|"
        r"details|check .* pages|fetch\\.py|check\\.py|text\\.py|apply\\.py"),
    ("Reading inputs", r"(?i)raw.?candidates|inputs|master_profile|preferences|CV_ATS|template|companies\\.json|profile"),
]
FEATURE_ORDER = ["Reading inputs", "Dedup vs tracker/seen", "Web search (more jobs)",
                 "Extra sources (BA API, careers, ATS)", "Verify links + read postings",
                 "Daily report", "job_posting.md + folders", "CV tailoring", "Cover letters",
                 "PDF render + page check", "Bookkeeping (tracker/seen)",
                 "Thinking / planning (no tool)", "Tool loading / memory / other"]
OTHER = "Tool loading / memory / other"


def tool_text(block):
    inp = block.get("input") or {}
    return " ".join(str(inp.get(k, "")) for k in ("description", "file_path", "command", "pattern", "path", "query", "url"))


def classify_tool(block):
    name = block.get("name", "")
    if name == "WebSearch" or block.get("type") == "server_tool_use":
        return "Web search (more jobs)"
    if name in ("WebFetch", "Agent", "Task"):
        return "Verify links + read postings"
    inp = block.get("input") or {}
    if name in ("Write", "Edit", "Read") and not inp.get("description"):
        return None  # a helper script: decided later by the command that runs it
    text = tool_text(block)
    for feature, rx in RULES:
        if re.search(rx, text):
            return feature
    return OTHER


def weight(u):
    cc = u.get("cache_creation") or {}
    w1h = int(cc.get("ephemeral_1h_input_tokens") or 0)
    w5m = int(u.get("cache_creation_input_tokens") or 0) - w1h
    return (int(u.get("input_tokens") or 0) + 1.25 * w5m + 2 * w1h
            + 0.1 * int(u.get("cache_read_input_tokens") or 0) + 5 * int(u.get("output_tokens") or 0))


def tokens(u):
    return sum(int(u.get(k) or 0) for k in
               ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens"))


def load_calls(path):
    """One entry per API call: (model, usage, [tool blocks], tool_use ids). Streaming splits a
    call into several lines with the same message id; merge them."""
    calls, order = {}, []
    results = {}  # tool_use_id -> approx tokens of its result
    for line in path.open():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        m = d.get("message") or {}
        if d.get("type") == "assistant" and m.get("usage"):
            c = calls.get(m["id"])
            if c is None:
                c = calls[m["id"]] = {"model": m.get("model", "?"), "usage": m["usage"], "blocks": []}
                order.append(m["id"])
            c["usage"] = m["usage"]  # the last copy carries the final output count
            c["blocks"] += [b for b in m.get("content") or [] if b.get("type") in ("tool_use", "server_tool_use")]
        elif d.get("type") == "user" and isinstance(m.get("content"), list):
            for b in m["content"]:
                if b.get("type") == "tool_result":
                    results[b.get("tool_use_id")] = len(json.dumps(b.get("content"))) // 4
    return [calls[i] for i in order], results


def resolve_script(block, calls):
    """A Write/Edit/Read of a helper file belongs to the step whose command uses that file."""
    fp = str((block.get("input") or {}).get("file_path", ""))
    base = Path(fp).name
    if base:
        for c in calls:
            for b in c["blocks"]:
                if b is not block and b.get("name") == "Bash" and base in str((b.get("input") or {}).get("command", "")):
                    f = classify_tool(b)
                    if f:
                        return f
    for feature, rx in RULES:  # no runner found: judge by the path itself
        if re.search(rx, fp):
            return feature
    return OTHER


def analyse(transcript):
    main_calls, results = load_calls(transcript)
    rows = defaultdict(lambda: {"calls": 0.0, "tokens": 0.0, "units": defaultdict(float)})
    tool_feature, tool_desc = {}, {}
    for c in main_calls:
        feats = [classify_tool(b) or resolve_script(b, main_calls) for b in c["blocks"]] or ["Thinking / planning (no tool)"]
        for b, f in zip(c["blocks"], feats):
            tool_feature[b.get("id")] = f
            inp = b.get("input") or {}
            tool_desc[b.get("id")] = (b.get("name", "") + ": " + str(inp.get("description") or inp.get("file_path")
                                       or inp.get("query") or inp.get("url") or inp.get("command") or "")[:70])
        share = 1 / len(feats)
        for f in feats:
            r = rows[f]
            r["calls"] += share
            r["tokens"] += tokens(c["usage"]) * share
            r["units"][c["model"]] += weight(c["usage"]) * share
    # Subagents (web-fetch helpers) all count as link verification.
    sub_dir = transcript.with_suffix("") / "subagents"
    for sf in sorted(sub_dir.glob("*.jsonl")) if sub_dir.exists() else []:
        sub_calls, _ = load_calls(sf)
        r = rows["Verify links + read postings"]
        for c in sub_calls:
            r["calls"] += 1
            r["tokens"] += tokens(c["usage"])
            r["units"][c["model"]] += weight(c["usage"])
    # Context baggage: a result of N tokens is re-read on every later main call.
    n = len(main_calls)
    pos = {b.get("id"): i for i, c in enumerate(main_calls) for b in c["blocks"]}
    baggage = sorted(((results.get(t, 0) * (n - pos[t] - 1), results.get(t, 0), tool_desc.get(t, ""), tool_feature.get(t))
                      for t in pos if t in results), reverse=True)[:8]
    return rows, baggage, n


def model_costs(run_json):
    try:
        d = json.loads(Path(run_json).read_text())
        return {k: float(v.get("costUSD") or 0) for k, v in (d.get("modelUsage") or {}).items()}
    except Exception:
        return {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("session")
    ap.add_argument("--run-json")
    ap.add_argument("--model-costs", help='e.g. "claude-opus-5-5=5.31,claude-haiku-5-5=0.32" (from usage.csv)')
    ap.add_argument("--csv")
    ap.add_argument("--kind", default="jobs-daily")
    ap.add_argument("--date", help="run date for the csv (default: transcript's last change)")
    a = ap.parse_args()
    t = Path(a.session)
    if not t.exists():
        t = PROJECT_DIR / f"{a.session}.jsonl"
    if not t.exists():
        sys.exit(f"transcript not found: {a.session}")
    rows, baggage, n = analyse(t)
    costs = model_costs(a.run_json) if a.run_json else {}
    if a.model_costs:
        costs = {k: float(v) for k, v in (x.split("=") for x in a.model_costs.split(","))}
    unit_tot = defaultdict(float)
    for r in rows.values():
        for m, u in r["units"].items():
            unit_tot[m] += u
    def cost(r):  # dollars if we know each model's real cost, else None
        if not costs:
            return None
        return sum(u / unit_tot[m] * costs.get(m, 0) for m, u in r["units"].items() if unit_tot[m])
    all_units = sum(unit_tot.values()) or 1
    total_tok = sum(r["tokens"] for r in rows.values()) or 1

    print(f"feature breakdown ({n} main calls, session {t.stem[:8]}):")
    print(f"  {'feature':38} {'calls':>6} {'tokens':>11} {'tok%':>5} {'cost%':>6}" + ("   cost $" if costs else ""))
    out = []
    for f in FEATURE_ORDER:
        if f not in rows:
            continue
        r = rows[f]
        units = sum(r["units"].values())
        c = cost(r)
        print(f"  {f:38} {r['calls']:6.0f} {r['tokens']:11,.0f} {100*r['tokens']/total_tok:5.0f} {100*units/all_units:6.1f}"
              + (f"   {c:6.2f}" if c is not None else ""))
        out.append({"feature": f, "calls": round(r["calls"], 1), "tokens": round(r["tokens"]),
                    "cost_share": round(units / all_units, 4), "cost_usd": "" if c is None else round(c, 4)})
    print("  biggest context baggage (result tokens x later calls that re-read it):")
    for carried, size, desc, f in baggage:
        print(f"    {carried:>10,} = {size:>6,} tok  [{f}] {desc}")
    if a.csv:
        p = Path(a.csv)
        new = not p.exists()
        with p.open("a", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=["date", "kind", "session", "feature", "calls", "tokens", "cost_share", "cost_usd"])
            if new:
                w.writeheader()
            date = a.date or datetime.fromtimestamp(t.stat().st_mtime).strftime("%F")
            for row in out:
                w.writerow({"date": date, "kind": a.kind, "session": t.stem, **row})


if __name__ == "__main__":
    main()
