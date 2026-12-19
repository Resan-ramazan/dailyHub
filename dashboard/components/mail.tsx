"use client";
import { useOptimistic, useTransition } from "react";
import { dismissMailAlerts, mailAlertToTodo } from "@/app/actions";

export type MailAlertView = {
  id: string; messageId: string; date: string; from: string; category: string;
  title: string; summary: string; action: string; due: string | null; tracker: string | null;
};

const LABEL: Record<string, string> = {
  interview: "Interview", action: "To do", deadline: "Deadline", official: "Official", other: "Note", rejection: "Rejection",
};
const DOT: Record<string, string> = { interview: "", action: "warn", deadline: "warn", official: "warn", other: "", rejection: "bad" };

const sender = (from: string) => from.replace(/\s*<.*>$/, "").replace(/^"|"$/g, "") || from;
const when = (d: string) => new Date(d.replace(" ", "T")).toLocaleDateString("en-GB", { day: "numeric", month: "short" });

export function MailAlerts({ alerts, lastScan }: { alerts: MailAlertView[]; lastScan: string | null }) {
  const [pending, start] = useTransition();
  const [shown, hide] = useOptimistic(alerts, (cur, ids: string[]) => cur.filter((a) => !ids.includes(a.id)));
  const drop = (ids: string[]) => start(async () => { hide(ids); await dismissMailAlerts(ids); });
  const toTodo = (id: string) => start(async () => { hide([id]); await mailAlertToTodo(id); });
  if (!shown.length) return null;
  const rejections = shown.filter((a) => a.category === "rejection");

  return (
    <section className="panel mail-alerts" aria-label="Mail that needs your attention" style={{ marginBottom: 28 }}>
      <div className="card-head">
        <span className="eyebrow">Mail · {shown.length} {shown.length === 1 ? "thing" : "things"} to look at</span>
        <span className="muted" style={{ fontSize: 12.5 }}>
          {lastScan && <>checked {new Date(lastScan).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })} · </>}
          {rejections.length > 1 && <button type="button" className="linkish" disabled={pending} onClick={() => drop(rejections.map((a) => a.id))}>clear {rejections.length} rejections</button>}
        </span>
      </div>
      <div className="list">
        {shown.map((a) => (
          <div key={a.id} className="todo mail-row">
            <span className={`dot ${DOT[a.category] ?? ""}`} aria-hidden style={{ marginTop: 7, alignSelf: "flex-start" }} />
            <span style={{ flex: 1, minWidth: 0 }}>
              <span className="todo-title static">{a.title}</span>
              <span className="todo-meta">
                <span>{LABEL[a.category] ?? "Note"}</span>
                <span>{sender(a.from)}</span>
                <span>{when(a.date)}</span>
                {a.due && <span style={{ color: "var(--ink)", fontWeight: 600 }}>due {new Date(a.due + "T12:00:00").toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" })}</span>}
                {a.category === "rejection" && a.tracker && <span>marked rejected in Job Radar</span>}
              </span>
              <span className="mail-summary">{a.summary}{a.action && <> <b>{a.action}</b></>}</span>
            </span>
            <span className="mail-actions">
              {a.messageId && <a className="btn sm" href={`message://%3C${encodeURIComponent(a.messageId)}%3E`}>Open</a>}
              {a.category !== "rejection" && <button type="button" className="btn sm" disabled={pending} onClick={() => toTodo(a.id)}>To todo</button>}
              <button type="button" className="btn sm" disabled={pending} onClick={() => drop([a.id])} aria-label={`Dismiss: ${a.title}`}>Done</button>
            </span>
          </div>
        ))}
      </div>
    </section>
  );
}
