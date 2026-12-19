# Daily Hub

A personal automation platform that runs on a Mac every morning. Before the day starts, it has:

- **found and scored new jobs** from 10+ sources (job APIs, the Federal Employment Agency, companies' own applicant tracking systems), checked that every link is a live original, and written a tailored CV and cover letter for the best five,
- **read the inbox** and turned rejections, interview invitations and deadlines into alerts, and marked rejected applications in the pipeline,
- **written an AI newsletter** with links to the day's most useful AI releases and projects,
- **prepared a study lesson**, quiz and flashcards for each learning track.

Once a week it also prepares **unsolicited applications** (Initiativbewerbungen): it researches target companies, writes the documents and an e-mail, and saves them as mail drafts. It never sends anything by itself.

Everything shows up in a local Next.js dashboard, together with an application pipeline, a document checklist per job, todos, habits, and a system page that shows whether each scheduled job ran.

Built by [Ramazan Alkoyun](https://github.com/Resan-ramazan), M.Sc. Artificial Intelligence student. Developed AI-first: the code was written together with coding agents (Claude Code), and the system itself orchestrates LLM agents.

![Job Radar overview: today's top matches, pipeline stats and the next scan](docs/jobs-overview.png)

| Application pipeline | Job analysis with tailored CV |
|---|---|
| ![Pipeline board](docs/pipeline.png) | ![Job page: score breakdown, ATS keyword check and the tailored CV](docs/job-documents.png) |

<sub>Screenshots use fictional demo data (`python3 docs/make_demo_data.py`): the candidate "Alex Example" and Microsoft's sample company names.</sub>

## How it works

```mermaid
flowchart LR
    subgraph launchd["macOS launchd (scheduled + catch-up)"]
        J[08:30 job search]
        N[07:30 newsletter]
        L[07:00 lessons]
        M[08:00 + 17:30 mail check]
        I[Mon 10:00 Initiativbewerbungen]
    end
    J --> F["fetch_jobs.py<br/>10+ job sources"]
    F --> C["claude -p<br/>score · verify links · tailor"]
    C --> P["render_pdf.py<br/>headless Chrome"]
    N --> X1["Codex<br/>web search · JSON schema"]
    L --> X2["Codex<br/>lesson · quiz · flashcards"]
    P --> D[(Files: Jobs/ News/ Lessons/)]
    X1 --> D
    X2 --> D
    M --> MS["mail_scan.py<br/>Mail.app → claude -p"]
    MS --> D
    I --> IC["claude -p<br/>research · CV · letter · e-mail"]
    IC --> MD["make_drafts.py<br/>Mail.app drafts, never sent"]
    MD --> D
    D --> UI["Next.js dashboard<br/>127.0.0.1:3333"]
    UI -- "My jobs: paste an ad" --> C
```

### Job search (`automation/`)
1. **Collect.** `fetch_jobs.py` reads the Arbeitnow API, the Federal Employment Agency's job board (Arbeitsagentur Jobbörse API) and the companies' own applicant tracking systems: Greenhouse, Lever, Ashby, Personio, Recruitee, SmartRecruiters, SAP SuccessFactors and Workday (the company list is `profile/companies.json`). It keeps student, junior and entry-level roles in Germany, drops ads that ask for 3+ years of experience, and removes duplicates and jobs already seen or tracked.
2. **Verify in code, not in the LLM.** Copies from aggregators are followed to the employer's original page and checked; dead ads are dropped, live originals are marked `verified_original`. Doing this mechanical work in Python instead of in the agent cut the daily run's tokens substantially.
3. **Score.** A Claude agent (`daily_prompt.md`) adds web-search results and scores each job on a 100-point rubric: career fit, must-have skills, role type, language and location.
4. **Tailor.** For the top five it writes a CV and a cover letter from the base CV, plus an analysis with an **ATS keyword check** (which of the ad's keywords the CV covers, and where).
5. **Render and track.** HTML becomes PDF in headless Chrome, page counts are checked (CV ≤ 2, letter = 1), and the jobs land in `Jobs/tracker.csv`, which the dashboard's pipeline edits.
6. **Checklist.** The agent also writes `application.json`: how to apply, the contact, the deadline, and every document the ad asks for, mapped to the document library in `profile/documents.json` (CV, transcripts, certificates, references…). The job page shows it as a checklist, so nothing is missing when you hit send. `backfill_application.py` derives it for older jobs without an LLM call.

**Backlog.** `check_open.py` checks whether the ads behind "to apply" cards are still open; closed ones fold away on the board. `backlog.py` turns the pile into a short ordered to-do list (deadline first, then score) and todos get apply and follow-up reminders.

**My jobs:** paste a link or the ad text into the dashboard and the same agent tailors documents for a job you found yourself (`run_custom.sh`, `custom_prompt.md`).

**No fabrication.** `profile/master_profile.md` is the single source of truth. The agents may reorder and rephrase its facts, but never add skills, numbers, employers or qualifiers it doesn't state. Work experience stays in reverse-chronological order.

### Unsolicited applications (`run_initiative.sh`)
Many good employers never post student jobs. Every Monday the next targets from `profile/initiative_targets.json` (priority, region, why they fit, contact) go to a Claude agent (`initiative_prompt.md`). It researches each company, finds the right contact or channel, and writes a CV, a cover letter and a short e-mail under the same no-fabrication rules. `make_drafts.py` then saves each e-mail with both PDFs attached as a draft in Mail.app (which syncs to Gmail). Nothing is ever sent automatically. The dashboard's **Initiativ** page lists every package by region and channel, with a status (prepared → sent → replied / rejected).

### Mail check (`mail_scan.py`)
Twice a day the script reads new messages from Mail.app via AppleScript and asks Claude which ones need attention: rejections, interview invitations, requests (send documents, coding test, sign), deadlines and mail from authorities or the university. Plain confirmations, newsletters and ads are ignored. Each alert gets a category, a one-line summary, the action to take and a due date, and shows up on the home page. Rejections and interviews are matched to the application in the tracker, and rejected applications are marked automatically. Mail content stays on the machine: alert files are git-ignored.

### Newsletter and lessons (`newsletter/`, `learn/`)
Both call OpenAI Codex with live web search and a JSON schema, so the dashboard always gets structured data. Learning tracks keep a memory of covered topics and the reader's feedback ("too easy", "review this"), which goes into the next prompt. Flashcards use Leitner spaced repetition. Lecture transcripts can be pasted in and are re-taught from zero.

### Reliability
These run unattended on a laptop that sleeps, so each job:
- runs under `caffeinate` (no sleep mid-run) and `timeout` (a hung run ends and frees its lock),
- takes a lock directory, so the same job never runs twice at once,
- writes start/end markers to a log that the dashboard reads for its status light,
- is retried by `catchup.sh` (every 15 minutes) if its scheduled time passed while the Mac was off or asleep,
- treats a lock left over from before the last reboot as stale, so a crash never blocks the next run,
- uploads results to GitHub behind a shared git lock, so two jobs never commit at the same time.

The dashboard's **System** page reads the logs and schedules and shows each job as ok, running, failed, missed or pending.

### Cost tracking
Every automated run appends its tokens and cost to a `usage.csv` (`record_usage.py`, for Claude and Codex runs). `usage_breakdown.py` reads Claude Code's own session transcript and splits one run's cost by pipeline step (collecting, scoring, tailoring, rendering, bookkeeping), judged by the tools each API call used and the files it touched. That showed where the tokens went, and is why link checks and duplicate filtering moved from the agent into Python.

## Tech stack
Python 3 · zsh · macOS launchd · AppleScript (Mail.app) · Claude Code CLI · OpenAI Codex · headless Chrome · Next.js 16 · React 19 · TypeScript

## Setup
1. Clone to `~/DailyHub` (the scripts and launchd files expect that path; change `ROOT` in the scripts if you use another one).
2. Replace `profile/master_profile.md` and `CV/base_cv.html` with your own facts and CV. Edit `profile/preferences.json` (cities, keywords), `profile/companies.json`, `profile/documents.json` and, for unsolicited applications, `profile/initiative_targets.json` (the shipped one is example data). Set your sender address in `automation/make_drafts.py`.
3. Install the [Claude Code CLI](https://docs.claude.com/en/docs/claude-code) and log in. For the newsletter and lessons, install OpenAI Codex.
4. Dashboard: `cd dashboard && npm ci && npm run build && npm start`, then open http://127.0.0.1:3333.
5. Schedule: copy `automation/com.dailyhub.*.plist` to `~/Library/LaunchAgents/`, replace `YOUR_USER` with your macOS user name, and `launchctl load` them.

Run one job by hand: `zsh automation/run_daily.sh` (or `run_mail.sh`, `run_initiative.sh`). The mail check and drafts need Mail.app with your account set up, and macOS will ask once for permission to control it. Write a public copy of a private fork: `python3 automation/export_public.py`.

## Privacy
All personal data (profile, CVs, applications, notes) lives in folders that `.gitignore` excludes. This repository is exported from a private one by `export_public.py`, which strips personal details and fails if any are left.
