"use client";
import { useOptimistic, useTransition } from "react";
import { toggleChecklist } from "@/app/actions";
import type { Application, LibraryDoc } from "@/lib/jobs";

const BASIC = new Set(["cv", "cover_letter"]);

/** What this ad asks for, as a tickable list. Extra documents (beyond CV + letter) are highlighted. */
export function ApplicationChecklist({ date, folder, app, library, ticks, pdfs }: {
  date: string;
  folder: string;
  app: Application;
  library: LibraryDoc[];
  ticks: Record<string, boolean>;
  /** Which tailored PDFs exist in the folder, so CV / letter count as prepared. */
  pdfs: { cv: boolean; cover: boolean };
}) {
  const [, start] = useTransition();
  const [state, setOptimistic] = useOptimistic(ticks, (s, p: { item: string; done: boolean }) => ({ ...s, [p.item]: p.done }));
  const lib = new Map(library.map((d) => [d.id, d]));
  const flip = (item: string) => {
    const done = !state[item];
    start(async () => { setOptimistic({ item, done }); await toggleChecklist(date, folder, item, done); });
  };

  const docs = app.documents;
  const fields = app.form_fields ?? [];
  const items = [...docs.map((d) => `doc:${d.id}`), ...fields.map((_, i) => `field:${i}`)];
  const done = items.filter((i) => state[i]).length;
  const missing = docs.filter((d) => d.required && !BASIC.has(d.id) && lib.get(d.id)?.have !== true);

  return (
    <section className="panel checklist">
      <div className="checklist-head">
        <div className="eyebrow">What the application needs</div>
        <span className="muted mono" style={{ fontSize: 12 }}>{done}/{items.length} ready</span>
      </div>
      {missing.length > 0 && (
        <p className="checklist-warn">
          Not in your document library yet: {missing.map((d) => lib.get(d.id)?.label ?? d.label).join(", ")}.
          Get {missing.length > 1 ? "them" : "it"} before applying (profile/documents.json).
        </p>
      )}
      <ul className="checklist-list">
        {docs.map((d) => {
          const key = `doc:${d.id}`;
          const l = lib.get(d.id);
          const prepared = (d.id === "cv" && pdfs.cv) || (d.id === "cover_letter" && pdfs.cover);
          const extra = !BASIC.has(d.id);
          return (
            <li key={key} data-done={!!state[key]}>
              <label>
                <input type="checkbox" checked={!!state[key]} onChange={() => flip(key)} />
                <span className={extra && d.required ? "ck-label extra" : "ck-label"}>{d.label}</span>
                {!d.required && <span className="tag">optional</span>}
                {prepared && <span className="tag tag-open">prepared</span>}
                {!prepared && extra && l?.have === true && <span className="tag tag-open">in library</span>}
                {!prepared && extra && l?.have === false && <span className="tag tag-mine">missing</span>}
              </label>
              {(d.note && d.note !== "optional") || (extra && l?.where) ? (
                <div className="ck-note">{d.note && d.note !== "optional" ? d.note : l?.where}</div>
              ) : null}
            </li>
          );
        })}
      </ul>
      {fields.length > 0 && (
        <>
          <div className="eyebrow" style={{ margin: "14px 0 8px" }}>Form / letter must mention</div>
          <ul className="checklist-list">
            {fields.map((f, i) => {
              const key = `field:${i}`;
              return (
                <li key={key} data-done={!!state[key]}>
                  <label><input type="checkbox" checked={!!state[key]} onChange={() => flip(key)} /><span className="ck-label">{f}</span></label>
                </li>
              );
            })}
          </ul>
        </>
      )}
      <dl className="checklist-facts">
        {app.apply_via && <><dt>Apply via</dt><dd>{app.apply_via}</dd></>}
        {app.deadline && <><dt>Deadline</dt><dd>{app.deadline}</dd></>}
        {app.contact && <><dt>Contact</dt><dd>{app.contact}</dd></>}
      </dl>
      {(!app.stated || app.source === "parsed") && (
        <p className="muted" style={{ fontSize: 12, margin: "10px 0 0" }}>
          {!app.stated ? "The ad lists no documents: CV + cover letter assumed. Check the apply form. " : ""}
          {app.source === "parsed" ? "Parsed from the older analysis notes; double-check on the ad." : ""}
        </p>
      )}
    </section>
  );
}
