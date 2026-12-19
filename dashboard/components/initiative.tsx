"use client";
import { useEffect, useMemo, useOptimistic, useState, useTransition } from "react";
import { updateInitiativeStatus } from "@/app/actions";

export type InitRow = {
  id: string; batch: string; date: string; company: string; city: string; website: string; lang: string;
  channel: string; to: string; applyUrl: string; draft: boolean; status: string;
  files: { name: string; kind: "cv" | "cover" | "bundle" | "notes"; href: string }[];
};

const STATUSES = ["prepared", "sent", "replied", "interview", "rejected", "skip"];
const LABEL: Record<string, string> = { prepared: "to send", sent: "sent", replied: "replied", interview: "interview", rejected: "rejected", skip: "skip" };
const CLS: Record<string, string> = { prepared: "s-to-apply", sent: "s-applied", replied: "s-interview", interview: "s-interview", rejected: "s-rejected", skip: "s-skipped" };
const DONE = new Set(["sent", "replied", "interview", "rejected"]);
// Closest first: Lübeck, then the Stormarn towns, then Hamburg; ready e-mail drafts before portals.
const cityRank = (c: string) => (/lübeck|stockelsdorf|schwartau/i.test(c) ? 0 : c && !/hamburg/i.test(c) ? 1 : /hamburg/i.test(c) ? 2 : 3);
const isMail = (r: InitRow) => r.channel === "email" && !!r.to;

function Status({ row }: { row: InitRow }) {
  const [pending, start] = useTransition();
  const [value, setValue] = useOptimistic(row.status);
  return (
    <select className={`select ${CLS[value] ?? ""}`} value={value} disabled={pending} aria-label={`Status ${row.company}`}
      onChange={(e) => { const next = e.target.value; start(async () => { setValue(next); await updateInitiativeStatus(row.id, next); }); }}>
      {(STATUSES.includes(value) ? STATUSES : [value, ...STATUSES]).map((s) => <option key={s} value={s}>{LABEL[s] ?? s}</option>)}
    </select>
  );
}

function Row({ r }: { r: InitRow }) {
  const cv = r.files.find((f) => f.kind === "cv");
  const cover = r.files.find((f) => f.kind === "cover");
  const bundle = r.files.find((f) => f.kind === "bundle");
  const notes = r.files.find((f) => f.kind === "notes");
  return (
    <div className="init-row" data-done={DONE.has(r.status) || r.status === "skip"}>
      <div className="init-main">
        <div className="init-name">
          {r.website ? <a href={r.website} target="_blank" rel="noreferrer">{r.company}</a> : r.company}
        </div>
        <div className="init-meta muted">
          {r.city || "—"} · {r.lang || "?"} · {isMail(r) ? <>e-mail {r.to}{r.draft && <span className="chip-s hot" style={{ marginLeft: 6 }}>draft in Mail</span>}</> : "portal / form"}
        </div>
      </div>
      <div className="init-actions">
        {r.applyUrl && <a className="btn sm ghost-accent" href={r.applyUrl} target="_blank" rel="noreferrer">{isMail(r) ? "Initiativ page" : "Apply here ↗"}</a>}
        {cv && <a className="chip-s" href={cv.href} target="_blank" rel="noreferrer">CV</a>}
        {cover && <a className="chip-s" href={cover.href} target="_blank" rel="noreferrer">Letter</a>}
        {bundle && <a className="chip-s" href={bundle.href} target="_blank" rel="noreferrer">Bundle</a>}
        {notes && <a className="chip-s" href={notes.href} target="_blank" rel="noreferrer">Notes</a>}
        <Status row={r} />
      </div>
    </div>
  );
}

export default function InitiativeBoard({ rows }: { rows: InitRow[] }) {
  const [q, setQ] = useState("");
  const [batch, setBatch] = useState("all");
  const [area, setArea] = useState("all");
  const [chan, setChan] = useState("all");
  const [stat, setStat] = useState("open");
  const [goal, setGoal] = useState(10);
  useEffect(() => { const g = Number(localStorage.getItem("initGoal")); if (g) setGoal(g); }, []);
  const pickGoal = (g: number) => { setGoal(g); localStorage.setItem("initGoal", String(g)); };

  const batches = useMemo(() => [...new Set(rows.map((r) => r.batch))].sort().reverse(), [rows]);
  const done = rows.filter((r) => DONE.has(r.status)).length;
  const skipped = rows.filter((r) => r.status === "skip").length;
  const open = rows.filter((r) => r.status === "prepared");
  const sorted = (list: InitRow[]) => [...list].sort((a, b) => cityRank(a.city) - cityRank(b.city) || Number(isMail(b)) - Number(isMail(a)) || a.company.localeCompare(b.company));
  const next = sorted(open).slice(0, goal);

  const shown = sorted(rows.filter((r) =>
    (batch === "all" || r.batch === batch) &&
    (area === "all" || (area === "luebeck" ? cityRank(r.city) === 0 : area === "stormarn" ? cityRank(r.city) === 1 : area === "hamburg" ? cityRank(r.city) === 2 : true)) &&
    (chan === "all" || (chan === "email" ? isMail(r) : !isMail(r))) &&
    (stat === "all" || (stat === "open" ? r.status === "prepared" : r.status === stat)) &&
    (!q || `${r.company} ${r.city} ${r.to}`.toLowerCase().includes(q.toLowerCase()))));

  const pct = rows.length ? Math.round(((done + skipped) / rows.length) * 100) : 0;
  return (
    <>
      <div className="panel" style={{ display: "grid", gap: 12 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", flexWrap: "wrap", gap: 8 }}>
          <span className="eyebrow">Campaign progress</span>
          <span className="muted">{done} sent · {skipped} skipped · {open.length} to send · {rows.length} total</span>
        </div>
        <div className="init-bar"><span style={{ width: `${pct}%` }} /></div>
      </div>

      <div className="panel" style={{ display: "grid", gap: 10, marginTop: 14 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
          <span className="eyebrow">Today&apos;s batch · next {goal} (closest first, ready e-mail drafts first)</span>
          <div className="chips">
            {[5, 10, 15].map((g) => <button key={g} className="chip" data-active={goal === g} onClick={() => pickGoal(g)}>{g}/day</button>)}
          </div>
        </div>
        {next.length ? next.map((r) => <Row key={r.id} r={r} />) : <p className="muted">Nothing left to send. 🎉</p>}
      </div>

      <div className="panel" style={{ display: "grid", gap: 10, marginTop: 14 }}>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
          <input className="input" placeholder="Search company, city, e-mail…" value={q} onChange={(e) => setQ(e.target.value)} style={{ flex: "1 1 220px" }} />
          <select className="select" value={batch} onChange={(e) => setBatch(e.target.value)} aria-label="Batch">
            <option value="all">All batches</option>{batches.map((b) => <option key={b} value={b}>{b}</option>)}
          </select>
          <select className="select" value={area} onChange={(e) => setArea(e.target.value)} aria-label="Area">
            <option value="all">All areas</option><option value="luebeck">Lübeck</option><option value="stormarn">Stormarn</option><option value="hamburg">Hamburg</option>
          </select>
          <select className="select" value={chan} onChange={(e) => setChan(e.target.value)} aria-label="Channel">
            <option value="all">E-mail + portal</option><option value="email">E-mail</option><option value="portal">Portal / form</option>
          </select>
          <select className="select" value={stat} onChange={(e) => setStat(e.target.value)} aria-label="Status filter">
            <option value="open">To send</option><option value="all">All statuses</option>
            {STATUSES.filter((s) => s !== "prepared").map((s) => <option key={s} value={s}>{LABEL[s]}</option>)}
          </select>
        </div>
        <div className="muted" style={{ fontSize: 13 }}>{shown.length} shown</div>
        {shown.map((r) => <Row key={r.id} r={r} />)}
      </div>
    </>
  );
}
