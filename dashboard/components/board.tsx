"use client";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState, useTransition } from "react";
import { updateStatus } from "@/app/actions";
import type { TrackedJob } from "@/lib/jobs";
import StatusSelect from "./StatusSelect";
import { FoundWhen, StatusPill, statusClass } from "./ui";

const COLUMNS = ["to apply", "applied", "interview", "offer", "rejected"] as const;
/** Old "to apply" cards fold away unless check_open.py confirmed the ad is still open. */
const FRESH_DAYS = 7;

// ---------- Derived facets ----------
type Kind = "werkstudent" | "hiwi" | "intern" | "junior" | "other";
const KINDS: { id: Kind | "all"; label: string }[] = [
  { id: "all", label: "All" }, { id: "werkstudent", label: "Werkstudent" }, { id: "hiwi", label: "HiWi" },
  { id: "intern", label: "Internship" }, { id: "junior", label: "Junior / Graduate" },
];
function kindOf(title: string): Kind {
  const t = title.toLowerCase();
  if (/hiwi|hilfskraft|student assistant|research assistant/.test(t)) return "hiwi";
  if (/werkstudent|working student|studentische/.test(t)) return "werkstudent";
  if (/intern|praktik|abschlussarbeit|thesis/.test(t)) return "intern";
  if (/junior|graduate|entry|berufseinstieg|absolvent|associate|trainee/.test(t)) return "junior";
  return "other";
}
const KIND_LABEL: Record<Kind, string> = { werkstudent: "Werkstudent", hiwi: "HiWi", intern: "Internship", junior: "Junior", other: "Full-time" };

const PLACES = [
  { id: "all", label: "Anywhere", rx: /.*/ },
  { id: "luebeck", label: "Lübeck", rx: /l(ü|ue|u)beck|stockelsdorf|bad schwartau/i },
  { id: "hamburg", label: "Hamburg", rx: /hamburg|norderstedt|wedel|finkenwerder|fuhlsb/i },
  { id: "kiel", label: "Kiel", rx: /kiel/i },
  { id: "remote", label: "Remote", rx: /remote|home.?office/i },
];
const AD = [{ id: "all", label: "Any" }, { id: "open", label: "Still open" }, { id: "closed", label: "Closed" }];
const MATCH = [{ id: 0, label: "Any" }, { id: 70, label: "70+" }, { id: 80, label: "80+" }];

type Filters = { q: string; kind: string; place: string; ad: string; min: number; mine: boolean; sort: "match" | "new" };
const DEFAULTS: Filters = { q: "", kind: "all", place: "all", ad: "all", min: 0, mine: false, sort: "match" };

function cutoffDate() {
  const d = new Date();
  d.setDate(d.getDate() - FRESH_DAYS);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

// ---------- URL state (shareable, survives reload; no server round trip) ----------
function readUrl(): Filters {
  if (typeof window === "undefined") return DEFAULTS;
  const p = new URLSearchParams(window.location.search);
  return {
    q: p.get("q") ?? "", kind: p.get("kind") ?? "all", place: p.get("place") ?? "all", ad: p.get("ad") ?? "all",
    min: Number(p.get("min")) || 0, mine: p.get("mine") === "1", sort: p.get("sort") === "new" ? "new" : "match",
  };
}
function writeUrl(f: Filters) {
  const p = new URLSearchParams();
  if (f.q) p.set("q", f.q);
  if (f.kind !== "all") p.set("kind", f.kind);
  if (f.place !== "all") p.set("place", f.place);
  if (f.ad !== "all") p.set("ad", f.ad);
  if (f.min) p.set("min", String(f.min));
  if (f.mine) p.set("mine", "1");
  if (f.sort !== "match") p.set("sort", f.sort);
  const qs = p.toString();
  window.history.replaceState(null, "", window.location.pathname + (qs ? `?${qs}` : ""));
}

// ---------- Small pieces ----------
function Highlight({ text, q }: { text: string; q: string }) {
  if (!q) return <>{text}</>;
  const i = text.toLowerCase().indexOf(q.toLowerCase());
  if (i < 0) return <>{text}</>;
  return <>{text.slice(0, i)}<mark className="hl">{text.slice(i, i + q.length)}</mark>{text.slice(i + q.length)}</>;
}

function Seg<T extends string | number>({ label, value, options, onChange }: {
  label: string; value: T; options: { id: T; label: string }[]; onChange: (v: T) => void;
}) {
  return (
    <div className="seg-group">
      <span className="seg-label">{label}</span>
      <div className="seg" role="radiogroup" aria-label={label}>
        {options.map((o) => (
          <button key={String(o.id)} type="button" role="radio" aria-checked={value === o.id}
            className="seg-btn" data-on={value === o.id} onClick={() => onChange(o.id)}>{o.label}</button>
        ))}
      </div>
    </div>
  );
}

function MatchRing({ value }: { value: number }) {
  const tier = value >= 85 ? "hot" : value >= 75 ? "good" : "base";
  return (
    <span className="ring" data-tier={tier} style={{ ["--p" as string]: value }} aria-label={`Match ${value}%`}>
      <span className="num">{value}</span>
    </span>
  );
}

function AppliedButton({ j }: { j: TrackedJob }) {
  const [pending, start] = useTransition();
  return (
    <button type="button" className="btn sm ghost-accent" disabled={pending}
      onClick={() => start(async () => { await updateStatus(j.date, j.folder, "applied"); })}>
      {pending ? "Saving…" : "✓ Applied"}
    </button>
  );
}

function Card({ j, q }: { j: TrackedJob; q: string }) {
  const kind = kindOf(j.title);
  const tier = j.match >= 85 ? "hot" : j.match >= 75 ? "good" : "base";
  return (
    <article className="bcard" data-tier={tier}>
      <div className="bcard-top">
        <div className="bcard-co">
          {j.rank === 0 && <span className="tag tag-mine">Mine</span>}
          <span className="bcard-company"><Highlight text={j.company} q={q} /></span>
        </div>
        <MatchRing value={j.match} />
      </div>
      <Link href={`/jobs/job/${j.date}/${encodeURIComponent(j.folder)}`} className="bcard-title">
        <Highlight text={j.title} q={q} />
      </Link>
      <div className="bcard-meta">
        <span className="tag">{KIND_LABEL[kind]}</span>
        {j.location && <span className="bcard-loc" title={j.location}><Highlight text={j.location.split(/[(;/]/)[0].trim()} q={q} /></span>}
        <FoundWhen date={j.date} />
        {j.status === "to apply" && j.open === "open" && <span className="tag tag-open" title={`Checked ${j.openChecked}`}>Still open</span>}
        {j.status === "to apply" && j.open === "closed" && <span className="tag tag-closed" title={`Checked ${j.openChecked}`}>Closed</span>}
        {j.extraDocs && j.extraDocs.length > 0 && <span className="tag tag-docs" title={`Also needs: ${j.extraDocs.join(", ")}`}>+{j.extraDocs.length} doc{j.extraDocs.length > 1 ? "s" : ""}</span>}
        {j.url && <a className="link-ext" href={j.url} target="_blank" rel="noreferrer" title="Open the original ad">Ad ↗</a>}
      </div>
      <div className="bcard-foot">
        <StatusSelect date={j.date} folder={j.folder} status={j.status} />
        {j.status === "to apply" && j.open !== "closed" && <AppliedButton j={j} />}
      </div>
    </article>
  );
}

// ---------- Board ----------
export default function Board({ jobs }: { jobs: TrackedJob[] }) {
  const [f, setF] = useState<Filters>(DEFAULTS);
  const [ready, setReady] = useState(false);
  const search = useRef<HTMLInputElement>(null);

  useEffect(() => { setF(readUrl()); setReady(true); }, []);
  useEffect(() => { if (ready) writeUrl(f); }, [f, ready]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const typing = e.target instanceof HTMLElement && /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName);
      if (e.key === "/" && !typing) { e.preventDefault(); search.current?.focus(); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const set = <K extends keyof Filters>(k: K, v: Filters[K]) => setF((s) => ({ ...s, [k]: v }));
  const active = (Object.keys(DEFAULTS) as (keyof Filters)[]).filter((k) => k !== "sort" && f[k] !== DEFAULTS[k]).length;

  const pipeline = useMemo(() => jobs.filter((j) => j.status !== "skipped" && j.status !== "REMOVED"), [jobs]);
  const filtered = useMemo(() => {
    const q = f.q.trim().toLowerCase();
    const place = PLACES.find((p) => p.id === f.place) ?? PLACES[0];
    return pipeline.filter((j) =>
      (!q || `${j.company} ${j.title} ${j.location}`.toLowerCase().includes(q)) &&
      (f.kind === "all" || kindOf(j.title) === f.kind) &&
      place.rx.test(j.location) &&
      (f.ad === "all" || (j.status === "to apply" && j.open === f.ad)) &&
      j.match >= f.min &&
      (!f.mine || j.rank === 0));
  }, [pipeline, f]);

  const sortFn = (a: TrackedJob, b: TrackedJob) =>
    f.sort === "new" ? b.date.localeCompare(a.date) || b.match - a.match : b.match - a.match || b.date.localeCompare(a.date);

  // Funnel numbers are always over the whole pipeline, not the filter.
  const count = (s: string) => pipeline.filter((j) => j.status === s).length;
  const ready2send = pipeline.filter((j) => j.status === "to apply" && j.open === "open").length;
  const applied = count("applied"), interview = count("interview"), offer = count("offer"), rejected = count("rejected");
  const sent = applied + interview + offer + rejected;
  const replyRate = sent ? Math.round(((interview + offer + rejected) / sent) * 100) : 0;
  const cutoff = cutoffDate();
  const q = f.q.trim();

  return (
    <>
      <div className="panel funnel">
        <div className="fstat hot"><span className="fstat-v">{ready2send}</span><span className="fstat-l">Ready to send<br /><small>to apply · ad open</small></span></div>
        <div className="fstat"><span className="fstat-v">{sent}</span><span className="fstat-l">Sent<br /><small>applied or answered</small></span></div>
        <div className="fstat"><span className="fstat-v">{interview}</span><span className="fstat-l">Interviews</span></div>
        <div className="fstat"><span className="fstat-v">{offer}</span><span className="fstat-l">Offers</span></div>
        <div className="fstat"><span className="fstat-v">{replyRate}<small>%</small></span><span className="fstat-l">Reply rate<br /><small>{interview + offer + rejected} answers</small></span></div>
      </div>

      <div className="panel toolbar">
        <div className="tool-row">
          <label className="searchbox">
            <svg aria-hidden className="search-ico" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round"><circle cx="11" cy="11" r="7" /><path d="m20 20-3.6-3.6" /></svg>
            <input ref={search} className="search-input" placeholder="Search company, role or city" value={f.q}
              onChange={(e) => set("q", e.target.value)} onKeyDown={(e) => { if (e.key === "Escape") { set("q", ""); e.currentTarget.blur(); } }}
              aria-label="Search jobs" />
            {f.q ? <button type="button" className="search-clear" onClick={() => set("q", "")} aria-label="Clear search">×</button> : <kbd>/</kbd>}
          </label>
          <div className="tool-right">
            <select className="sort" value={f.sort} onChange={(e) => set("sort", e.target.value as Filters["sort"])} aria-label="Sort">
              <option value="match">Best match first</option>
              <option value="new">Newest first</option>
            </select>
            <button type="button" className="chip" data-active={f.mine} onClick={() => set("mine", !f.mine)}>Mine only</button>
            {active > 0 && <button type="button" className="reset" onClick={() => setF({ ...DEFAULTS, sort: f.sort })}>Reset {active}</button>}
          </div>
        </div>
        <div className="tool-row filters">
          <Seg label="Type" value={f.kind} options={KINDS} onChange={(v) => set("kind", v)} />
          <Seg label="Where" value={f.place} options={PLACES} onChange={(v) => set("place", v)} />
          <Seg label="Ad" value={f.ad} options={AD} onChange={(v) => set("ad", v)} />
          <Seg label="Match" value={f.min} options={MATCH} onChange={(v) => set("min", v)} />
        </div>
        <div className="result-line">
          {filtered.length === pipeline.length ? `${pipeline.length} jobs in the pipeline` : `${filtered.length} of ${pipeline.length} jobs match`}
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="panel empty-board">
          <p>No job matches these filters.</p>
          <button type="button" className="btn sm" onClick={() => setF({ ...DEFAULTS, sort: f.sort })}>Clear filters</button>
        </div>
      ) : (
        <div className="board">
          {COLUMNS.map((c) => {
            const all = pipeline.filter((j) => j.status === c).length;
            const list = filtered.filter((j) => j.status === c).sort(sortFn);
            // A search or an "Ad" filter shows everything it finds; otherwise old unconfirmed "to apply" cards fold away.
            const fold = c === "to apply" && !q && f.ad === "all";
            const visible = (j: TrackedJob) => !fold || (j.open !== "closed" && (j.date >= cutoff || j.open === "open"));
            const shown = list.filter(visible), folded = list.filter((j) => !visible(j));
            return (
              <section key={c} className={`panel col ${statusClass(c)}`}>
                <div className="col-head">
                  <StatusPill status={c} />
                  <span className="col-count">{list.length}{list.length !== all && <small>/{all}</small>}</span>
                </div>
                <div className="col-body">
                  {shown.map((j) => <Card key={j.date + j.folder} j={j} q={q} />)}
                  {folded.length > 0 && (
                    <details className="col-older">
                      <summary>{folded.length} closed or older than {FRESH_DAYS} days</summary>
                      <div className="col-body">{folded.map((j) => <Card key={j.date + j.folder} j={j} q={q} />)}</div>
                    </details>
                  )}
                  {!list.length && <div className="col-empty">—</div>}
                </div>
              </section>
            );
          })}
        </div>
      )}
    </>
  );
}
