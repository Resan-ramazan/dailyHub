#!/usr/bin/env python3
"""Writes application.json for job folders that predate it, by keyword-parsing job_posting.md.

No LLM call, so it costs nothing. It only reads what the earlier agent wrote in job_posting.md
(usually one "Documents: ..." sentence), so the result is marked "source": "parsed".
Never overwrites an application.json written by an agent (only earlier "parsed" ones are refreshed).

Usage: python3 automation/backfill_application.py [--all]   (default: only tracker rows with status "to apply")
"""
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JOBS = ROOT / "Jobs"

# Order matters: the first matching rule wins for a phrase; patterns are checked against the documents text.
RULES = [
    ("enrolment", r"immatrikulation|enrol+ment|studienbescheinigung|certificate of enrol"),
    ("transcript_current", r"notenübersicht|leistungsübersicht|notenspiegel|current (grades|transcript)|transcript of records|aktuelle[nr]? noten"),
    ("bachelor_degree", r"\btranscripts?\b|zeugnisse|hochschulzeugnis|bachelorzeugnis|degree certificate|diploma|abschlusszeugnis|grades"),
    ("work_references", r"arbeits-|arbeitszeugnis|references?\b|reference letter|empfehlung|recommendation"),
    ("language_certificates", r"sprachzertifikat|language certificate|ielts|toefl|goethe|telc"),
    ("certificates", r"(?<!enrolment )(?<!enrollment )certificates|zertifikat|nachweise"),
    ("work_permit", r"aufenthaltstitel|arbeitserlaubnis|work permit|residence permit"),
    ("portfolio", r"github|portfolio|code sample|arbeitsprobe"),
    ("photo", r"\bphoto\b|\bfoto\b"),
]
LABELS = {
    "cv": "CV", "cover_letter": "Cover letter", "enrolment": "Enrolment certificate (Immatrikulationsbescheinigung)",
    "transcript_current": "Current transcript (Notenübersicht)", "bachelor_degree": "Transcripts / degree certificates (Zeugnisse)",
    "work_references": "References (Arbeitszeugnisse)", "language_certificates": "Language certificates",
    "certificates": "Relevant certificates", "work_permit": "Work/residence permit", "portfolio": "GitHub / portfolio", "photo": "Photo",
}
FIELDS = [
    ("Earliest start date", r"start date|eintrittstermin|earliest start|frühestmöglich|starting date"),
    ("Weekly hours / availability", r"weekly (hours|availability)|availability|verfügbarkeit|wochenstunden|hours per week|h/week"),
    ("Salary expectation", r"salary expectation|gehaltsvorstellung|gehaltswunsch"),
    ("Internship duration", r"internship duration|praktikumsdauer|duration of the internship|required internship duration"),
    ("Mandatory internship proof", r"pflichtpraktikum|mandatory internship"),
]


def doc_text(md: str) -> str:
    """The text about how to apply: the "Application notes"/"How to apply" section plus lines that name uploads."""
    parts = []
    sec = re.search(r"(?ims)^##+ [^\n]*(application|apply|bewerbung)[^\n]*\n(.*?)(?=^## |\Z)", md)
    if sec:
        parts.append(sec.group(2))
    for m in re.finditer(r"(?im)^.*\b(documents\**:|required uploads|unterlagen|please (send|attach)|upload[^\n]*(cv|lebenslauf)).*$", md):
        parts.append(m.group(0))
    return "\n".join(parts)


def parse(md: str) -> dict:
    text = doc_text(md)
    low = text.lower()
    stated = bool(re.search(r"\b(cv|lebenslauf|resume)\b", low)) and not re.search(r"documents[^.\n]{0,15}not stated|nicht angegeben", low)
    docs = [{"id": "cv", "label": "CV", "required": True, "note": ""}]
    cl = re.search(r"cover letter|anschreiben|motivation", low)
    if not stated or cl:
        cl_opt = bool(cl and re.search(r"optional", low[cl.start(): cl.end() + 25]))
        docs.append({"id": "cover_letter", "label": "Cover letter", "required": not cl_opt, "note": "optional" if cl_opt else ""})
    seen = set()
    for did, pat in RULES:
        if did in seen:
            continue
        m = re.search(pat, low)
        if m:
            if did == "certificates" and "bachelor_degree" in seen and not re.search(r"zertifikat|(?<!degree )certificates", low):
                continue
            if did == "bachelor_degree" and "transcript_current" in seen and not re.search(r"zeugnisse|degree|diploma", low):
                continue
            seen.add(did)
            near = low[max(0, m.start() - 15): m.end() + 70]
            optional = bool(re.search(r"optional|nice to have|if available|falls vorhanden|gerne", near))
            docs.append({"id": did, "label": LABELS[did], "required": not optional, "note": "optional" if optional else ""})
    fields = [name for name, pat in FIELDS if re.search(pat, low)]
    contact = re.search(r"(?i)contact(?: person)?:\**\s*([^.\n]+)", md)
    deadline = re.search(r"(?i)deadline:\**\s*(\d{4}-\d{2}-\d{2})", md)
    via = re.search(r"(?i)apply (?:via|through|on)\s+([^.\n]+)", md)
    return {
        "source": "parsed",
        "stated": stated,
        "apply_via": via.group(1).strip(" *") if via else None,
        "contact": contact.group(1).strip(" *") if contact else None,
        "deadline": deadline.group(1) if deadline else None,
        "documents": docs,
        "form_fields": fields,
        "notes": "" if stated else "Not stated in the summary: open the ad and check the form.",
    }


def main():
    only_open = "--all" not in sys.argv
    rows = list(csv.DictReader(open(JOBS / "tracker.csv", encoding="utf8")))
    wrote = extra = 0
    for r in rows:
        if only_open and r.get("status") != "to apply":
            continue
        d = JOBS / r["date"] / r["folder"]
        post, out = d / "job_posting.md", d / "application.json"
        if not post.exists() or (out.exists() and json.loads(out.read_text()).get("source") != "parsed"):
            continue
        app = parse(post.read_text(encoding="utf8"))
        out.write_text(json.dumps(app, ensure_ascii=False, indent=1) + "\n", encoding="utf8")
        wrote += 1
        more = [x["id"] for x in app["documents"] if x["id"] not in ("cv", "cover_letter")]
        if more:
            extra += 1
            print(f"{r['date']} {r['company'][:28]:28} → {', '.join(more)}")
    print(f"\nWrote {wrote} application.json files; {extra} jobs need more than CV + cover letter.")


if __name__ == "__main__":
    main()
