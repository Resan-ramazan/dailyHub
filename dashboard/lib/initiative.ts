import "server-only";
import fs from "node:fs/promises";
import path from "node:path";
import { JOBS_DIR, parseCsv, csvField } from "./jobs";

// Initiativbewerbungen (unsolicited applications) live in Jobs/Initiative/<batch>/<NN_Company>/ and are
// listed in Jobs/initiative.csv. They are kept apart from the daily job pipeline (tracker.csv): a batch
// is worked through over many days, so it gets its own page with progress instead of daily cards.
const CSV = path.join(JOBS_DIR, "initiative.csv");
const INIT_DIR = path.join(JOBS_DIR, "Initiative");

export const INIT_STATUSES = ["prepared", "sent", "replied", "interview", "rejected", "skip"] as const;
export type InitStatus = (typeof INIT_STATUSES)[number];

export type InitFile = { name: string; kind: "cv" | "cover" | "bundle" | "notes"; href: string };
export type InitApp = {
  /** Folder relative to Jobs/Initiative, e.g. "2026-12-08_Bolge_Tarama/002_novomind"; the row's key. */
  id: string;
  batch: string;
  date: string;
  company: string;
  city: string;
  website: string;
  lang: string;
  channel: string;
  to: string;
  applyUrl: string;
  draft: boolean;
  status: string;
  files: InitFile[];
};

const href = (rel: string) => `/api/files/${["Initiative", ...rel.split("/")].map(encodeURIComponent).join("/")}`;

function relFolder(folder: string): string | null {
  const abs = path.resolve(folder);
  if (!abs.startsWith(INIT_DIR + path.sep)) return null;
  return path.relative(INIT_DIR, abs).split(path.sep).join("/");
}

async function readDetails(rel: string) {
  const dir = path.join(INIT_DIR, ...rel.split("/"));
  const names = await fs.readdir(dir).catch(() => [] as string[]);
  let email: Record<string, unknown> = {};
  try { email = JSON.parse(await fs.readFile(path.join(dir, "email.json"), "utf8")); } catch {}
  const notes = await fs.readFile(path.join(dir, "notes.md"), "utf8").catch(() => "");
  const city = notes.match(/^- City: ([^|\n]*)/m)?.[1].trim() ?? "";
  const website = notes.match(/Website: (https?:\/\/\S+)/)?.[1] ?? "";
  const initUrl = notes.match(/Initiativbewerbung explicitly offered: YES – (https?:\/\/\S+)/)?.[1] ?? "";
  const files: InitFile[] = [];
  for (const n of names.sort()) {
    const kind = /^cv_.*\.pdf$/i.test(n) ? "cv" : /^cover.*\.pdf$/i.test(n) ? "cover" : /komplett.*\.pdf$/i.test(n) ? "bundle" : n === "notes.md" ? "notes" : null;
    if (kind) files.push({ name: n, kind, href: href(`${rel}/${n}`) });
  }
  const s = (k: string) => (typeof email[k] === "string" ? (email[k] as string) : "");
  return { city, website, to: s("to"), applyUrl: s("portal_url") || initUrl, channelJson: s("channel"), draft: email.draft === "yes", files };
}

export async function readInitiative(): Promise<InitApp[]> {
  let text: string;
  try { text = await fs.readFile(CSV, "utf8"); } catch { return []; }
  const [head, ...rows] = parseCsv(text);
  if (!head) return [];
  const i = (k: string) => head.indexOf(k);
  const out: InitApp[] = [];
  for (const r of rows) {
    const rel = relFolder(r[i("folder")] ?? "");
    if (!rel) continue;
    const d = await readDetails(rel);
    out.push({
      id: rel,
      batch: rel.split("/")[0],
      date: r[i("date")] ?? "",
      company: r[i("company")] ?? "",
      city: d.city,
      website: d.website,
      lang: (r[i("language")] ?? "").toUpperCase(),
      channel: d.channelJson || r[i("channel")] || "",
      to: d.to,
      applyUrl: d.applyUrl,
      draft: d.draft,
      status: r[i("status")] || "prepared",
      files: d.files,
    });
  }
  return out;
}

/** Rewrites only the status column of the row whose folder is Jobs/Initiative/<id>. */
export async function setInitiativeStatus(id: string, status: InitStatus) {
  const rows = parseCsv(await fs.readFile(CSV, "utf8"));
  const head = rows[0];
  const fi = head.indexOf("folder"), si = head.indexOf("status");
  let hit = false;
  for (const r of rows.slice(1)) {
    if (relFolder(r[fi] ?? "") === id) { r[si] = status; hit = true; }
  }
  if (!hit) throw new Error(`No initiative row for ${id}`);
  const tmp = CSV + ".tmp";
  await fs.writeFile(tmp, rows.map((r) => r.map(csvField).join(",")).join("\n") + "\n", "utf8");
  await fs.rename(tmp, CSV);
}
