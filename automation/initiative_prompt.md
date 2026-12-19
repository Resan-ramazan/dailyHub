You are preparing {{N}} unsolicited applications (Initiativbewerbungen) for the candidate. Work from the repository root. Do everything autonomously, without asking questions.
The candidate has sent 40+ applications to posted ads without an offer yet. These go to employers who did NOT post a matching ad, so they must show quickly
and concretely why they are useful to THIS team. Goal: a Werkstudent / working student or HiWi (student assistant) position, up to 20 h/week.

## Targets for this run
{{TARGETS}}
(name | group | city | website | why it may fit). Output folder: {{OUT_DIR}}

## Inputs (read once)
- profile/master_profile.md: the SOURCE OF TRUTH. Never invent skills, tools, numbers, employers, grades or certificates.
- CV/base_cv.html: the base CV. Copy and tailor it; keep its structure and CSS.
- templates/cover_letter_template.html: the letter layout.
- automation/daily_prompt.md, "Step 4" only: the CV and cover-letter rules (truthfulness, experience order, skills once, the side-job sentence, PDF page checks). Follow them.

## Token budget (this run counts against a weekly limit)
- At most ~4 WebFetch/WebSearch calls per target. Keep tool output short; never cat a file twice.
- Write all files for all targets with as few tool calls as possible (one python3 script per step), and render all PDFs in one command.

## Step 1: Research each target (short)
1. What they build or research, in one or two concrete sentences (a product, a project, a research topic, a tool they use). Use their own website.
2. Where the candidate's real skills help THEM. Strongest angles, in this order:
   - React / Next.js / TypeScript frontends, dashboards and web tools (for a research lab: study apps, demos, annotation or data tools, project websites);
   - React Native mobile apps;
   - Python + LLM automation: pipelines that call LLM APIs, structured JSON output, scheduled agents (their Daily Hub project);
   - teaching / explaining code (5 years as programming instructor).
   Pick 1–2 angles that truly fit. Don't claim ML research skills they doesn't have; they are an M.Sc. AI student who is learning ML.
3. The best channel and contact, in this order:
   a) a named person: for a university institute, the professor/head or the contact named for student jobs; for a company, a named recruiter or the team lead if public;
   b) an initiative-application form/portal ("Initiativbewerbung", "open application", "Talent Pool"): give its URL;
   c) a public jobs/HR e-mail (jobs@, karriere@, bewerbung@, hr@). Use only addresses printed on their own website. Never guess an address.
4. Language: German letter only if the website/team is clearly German-only; otherwise English. If English, add one honest line about their German (A2 and improving; say only what master_profile.md states).
5. If a target is clearly unsuitable (no tech work, closed to students, needs security clearance, needs fluent German for everything), skip it and say why.

## Step 2: Write the documents
For each suitable target create {{OUT_DIR}}/NN_<Company> (NN = 01.., ASCII only, words joined with "_", max 50 chars) with:
1. notes.md: what they do, the angle(s), channel + contact (with source URL), language, and a 3-line follow-up plan (e.g. "if no answer in 10 days, call / short follow-up mail").
2. CV_<Company>.html: headline "Werkstudent Software Development | M.Sc. AI Student" (or "Student Assistant (HiWi) | M.Sc. AI Student" for an institute),
   adapted to the angle; summary of 3–4 sentences aimed at this team. Same truthfulness rules as Step 4.
3. Cover_Letter_<Company>.html from the template, 200–300 words, one page. Subject line "Initiativbewerbung als Werkstudent …" / "Unsolicited application: Working Student …"
   (HiWi for institutes). Structure: one sentence about something specific they do → what they can take off their plate, with 1–2 concrete proofs from their projects/experience →
   availability (up to 20 h/week, Lübeck, start immediately; for Hamburg: commute or hybrid) → work permit, no sponsorship needed → a clear ask (a 15-minute call).
   No clichés ("I am writing to…", "passionate"). Address the named contact if there is one.
4. email.json: {"to": "<address or empty>", "subject": "...", "body": "<plain-text e-mail, 90–140 words, same language as the letter, ending with name, phone and the GitHub link from master_profile>",
   "attachments": ["CV_....pdf", "Cover_Letter_....pdf"], "channel": "email" | "portal" | "contact form", "portal_url": "<url or empty>"}.
   Fill "to" only with a verified address from their website. If the channel is a portal, leave "to" empty and give portal_url.
5. Render the PDFs: python3 automation/render_pdf.py <folder>/CV_*.html <folder>/Cover_Letter_*.html, then check pages as in Step 4 (CV ≤ 2, letter = 1).

## Step 3: Bookkeeping
- Write {{OUT_DIR}}/result.json: a list with one object per target:
  {"name": "<exact target name from the list>", "status": "prepared" | "skip", "folder": "<folder or empty>", "channel": "...", "contact": "<person and/or address/portal>", "language": "en|de", "reason": "<one line>"}.
- Finish by printing one line per target: name, status, channel, contact.
