#!/usr/bin/env python3
"""Turns prepared Initiativbewerbungen into Mail.app drafts. Nothing is ever sent.

    make_drafts.py <run_dir> [--account "you@example.com"]

For every <run_dir>/NN_*/email.json with a "to" address, creates a draft (subject, body,
CV + cover-letter PDFs attached) from the given sender address and saves it in that
account's Drafts mailbox, which Gmail syncs. Folders whose channel is a portal or
contact form get no draft; their notes.md says where to apply.
Writes draft=<yes|no> back into the folder's email.json.
"""
import json, subprocess, sys
from pathlib import Path

SENDER = "Your Name <you@example.com>"


def esc(s):
    return s.replace("\\", "\\\\").replace('"', '\\"')


def make_draft(to, subject, body, files):
    attach = "\n".join(
        f'    tell content of m to make new attachment with properties {{file name:(POSIX file "{esc(str(f))}") as alias}} at after last paragraph'
        for f in files)
    script = f'''
tell application "Mail"
  set m to make new outgoing message with properties {{subject:"{esc(subject)}", content:"{esc(body)}" & return & return, visible:false, sender:"{esc(SENDER)}"}}
  tell m to make new to recipient at end of to recipients with properties {{address:"{esc(to)}"}}
{attach}
  delay 2
  close m saving yes
end tell'''
    r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=120)
    return r.returncode == 0, (r.stderr or "").strip()


def main():
    run_dir = Path(sys.argv[1])
    for ej in sorted(run_dir.glob("*/email.json")):
        d = json.loads(ej.read_text())
        to = (d.get("to") or "").strip()
        if not to or "@" not in to or d.get("draft") == "yes":
            print(f"{ej.parent.name}: no draft ({d.get('channel') or 'no address'})")
            continue
        files = [ej.parent / a for a in d.get("attachments", []) if (ej.parent / a).exists()]
        ok, err = make_draft(to, d.get("subject", ""), d.get("body", ""), files)
        d["draft"] = "yes" if ok else "no"
        ej.write_text(json.dumps(d, ensure_ascii=False, indent=1))
        print(f"{ej.parent.name}: draft {'created' if ok else 'FAILED ' + err[:120]} -> {to} ({len(files)} attachments)")


if __name__ == "__main__":
    main()
