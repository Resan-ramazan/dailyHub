import "server-only";
import path from "node:path";
import { PERSONAL_DIR, readJson, updateJson } from "./store";

/** Alerts written by automation/mail_scan.py (Mail.app -> Claude Haiku). The file is git-ignored. */
export const MAIL_FILE = path.join(PERSONAL_DIR, "mail_alerts.json");

export type MailCategory = "rejection" | "interview" | "action" | "deadline" | "official" | "other";
export type MailAlert = {
  id: string; account: string; messageId: string; date: string; from: string; subject: string;
  category: MailCategory; title: string; summary: string; action: string; due: string | null;
  tracker: string | null; dismissed: boolean; createdAt: string;
};
type MailFile = { alerts: MailAlert[]; lastScan?: string };

// Things to act on first; rejections are news, not tasks.
const ORDER: MailCategory[] = ["interview", "action", "deadline", "official", "other", "rejection"];

export async function readMailAlerts() {
  const data = await readJson<MailFile>(MAIL_FILE, { alerts: [] });
  const open = data.alerts
    .filter((a) => !a.dismissed)
    .sort((a, b) => ORDER.indexOf(a.category) - ORDER.indexOf(b.category) || b.date.localeCompare(a.date));
  return { open, lastScan: data.lastScan ?? null };
}

export async function dismissMail(ids: string[]) {
  const set = new Set(ids);
  await updateJson<MailFile>(MAIL_FILE, { alerts: [] }, (d) => {
    for (const a of d.alerts) if (set.has(a.id)) a.dismissed = true;
  });
}

export async function findMail(id: string) {
  const data = await readJson<MailFile>(MAIL_FILE, { alerts: [] });
  return data.alerts.find((a) => a.id === id) ?? null;
}
