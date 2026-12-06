/**
 * What the desktop reads on the user's PC for "O meu agente" (the connectors marked device:
 * backend/src/connectors/catalog.py), the way OpenJarvis' local connectors do (obsidian.py,
 * whatsapp.py, apple_*.py, imessage.py), reimplemented here. Nothing leaves the PC except
 * the items, sent to the user's own BAIO (index.mjs). Each reader gives
 * { source, items: [{ref, title, body, who, people, at, url, meta}] } and is the whole of
 * that source now (so what was deleted here is deleted there).
 *
 *   obsidian(folder)       .md / .markdown / .txt, front matter out
 *   whatsapp(folder)       the exported chats (.txt), one item per chat and day
 *   appleHealth(file)      export.xml: steps, sleep, resting heart rate, energy, per day
 *   mac.notes() / calendar() / contacts() / imessage() / music()   only on a Mac
 *
 * The Mac databases are read with the system's sqlite3 (read-only, -json): no native module.
 */

import { execFile } from "node:child_process";
import { createReadStream } from "node:fs";
import { readdir, readFile, stat } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import readline from "node:readline";
import { promisify } from "node:util";
import { gunzipSync } from "node:zlib";

const run = promisify(execFile);
export const MAX_FILES = 2000;
export const MAX_BYTES = 200_000;
export const MAX_BODY = 20_000;
const APPLE_EPOCH = Date.UTC(2001, 0, 1) / 1000; // seconds: Apple's timestamps start here
const DAYS = 30;

const iso = (ms) => (Number.isFinite(ms) ? new Date(ms).toISOString() : null);
export const fromApple = (seconds) => (seconds == null ? null : iso((APPLE_EPOCH + Number(seconds)) * 1000));

/** Files under a folder (not hidden ones, not .obsidian/.trash), up to MAX_FILES. */
async function walk(folder, exts, out = []) {
  let entries;
  try {
    entries = await readdir(folder, { withFileTypes: true });
  } catch {
    return out;
  }
  for (const e of entries) {
    if (out.length >= MAX_FILES || e.name.startsWith(".")) continue;
    const full = path.join(folder, e.name);
    if (e.isDirectory()) await walk(full, exts, out);
    else if (exts.includes(path.extname(e.name).toLowerCase())) out.push(full);
  }
  return out;
}

/** The front matter (--- ... ---) apart from the text. */
export function frontMatter(text) {
  const m = /^---\r?\n([\s\S]*?)\r?\n---\r?\n?/.exec(text);
  if (!m) return { meta: {}, body: text };
  const meta = {};
  for (const line of m[1].split(/\r?\n/)) {
    const kv = /^([\w-]+):\s*(.*)$/.exec(line);
    if (kv) meta[kv[1]] = kv[2].replace(/^["']|["']$/g, "");
  }
  return { meta, body: text.slice(m[0].length) };
}

export async function obsidian(folder) {
  const items = [];
  for (const file of await walk(folder, [".md", ".markdown", ".txt"])) {
    const info = await stat(file);
    if (info.size > MAX_BYTES) continue;
    const { meta, body } = frontMatter(await readFile(file, "utf8"));
    const rel = path.relative(folder, file).split(path.sep).join("/");
    items.push({
      ref: rel,
      title: meta.title || path.basename(file, path.extname(file)),
      body: body.slice(0, MAX_BODY),
      at: iso(info.mtimeMs),
      meta: { path: rel, tags: meta.tags || "" },
    });
  }
  return { source: "notes", items };
}

// 05/12/2026, 10:30 - Ana: texto   |   [05/12/26, 10:30:15] Ana: texto   |   12/5/24, 9:05 PM - Ana: texto
const LINE = /^\[?(\d{1,2})[/.](\d{1,2})[/.](\d{2,4}),?\s+(\d{1,2}):(\d{2})(?::\d{2})?\s*([AaPp][Mm])?\]?\s*(?:-\s*)?([^:]{1,60}):\s(.*)$/;

/** One exported chat: its lines as [{at, who, text}]; day first (pt), unless that can't be. */
export function parseChat(text) {
  const out = [];
  for (const raw of text.split(/\r?\n/)) {
    const m = LINE.exec(raw.replace(/[\u200e\u202f\u00a0]/g, " ").trim());
    if (!m) {
      if (out.length && raw.trim()) out.at(-1).text += "\n" + raw.trim(); // a message on several lines
      continue;
    }
    let [, a, b, y, h, min, ampm, who, said] = m;
    let day = Number(a), month = Number(b);
    if (month > 12) [day, month] = [month, day];
    let hour = Number(h) % 12;
    if (!ampm) hour = Number(h);
    else if (/p/i.test(ampm)) hour += 12;
    const year = Number(y) < 100 ? 2000 + Number(y) : Number(y);
    out.push({ at: new Date(year, month - 1, day, hour, Number(min)), who: who.trim(), text: said });
  }
  return out;
}

export async function whatsapp(folder) {
  const items = [];
  for (const file of await walk(folder, [".txt"])) {
    if ((await stat(file)).size > 20 * MAX_BYTES) continue;
    const chat = path.basename(file, ".txt").replace(/^(WhatsApp Chat with|Conversa do WhatsApp com)\s*/i, "");
    const days = new Map();
    for (const line of parseChat(await readFile(file, "utf8"))) {
      const key = line.at.toISOString().slice(0, 10);
      if (!days.has(key)) days.set(key, []);
      days.get(key).push(line);
    }
    for (const [day, lines] of days) {
      const people = [...new Set(lines.map((l) => l.who))];
      items.push({
        ref: `${chat}:${day}`,
        title: `WhatsApp: ${chat}`,
        body: lines.map((l) => `${l.who}: ${l.text}`).join("\n").slice(0, MAX_BODY),
        who: chat,
        people,
        at: lines[0].at.toISOString(),
        meta: { chat, messages: lines.length },
      });
    }
  }
  return { source: "messages", items };
}

const HEALTH = {
  HKQuantityTypeIdentifierStepCount: ["steps", "sum", "passos"],
  HKQuantityTypeIdentifierActiveEnergyBurned: ["energy", "sum", "kcal ativas"],
  HKQuantityTypeIdentifierRestingHeartRate: ["resting_hr", "avg", "bpm em repouso"],
  HKCategoryTypeIdentifierSleepAnalysis: ["sleep_h", "sleep", "horas de sono"],
};

/** export.xml (it can be big: read line by line), the last DAYS days summed per day. */
export async function appleHealth(file, now = Date.now()) {
  const since = now - DAYS * 86_400_000;
  const days = new Map();
  const lines = readline.createInterface({ input: createReadStream(file, "utf8"), crlfDelay: Infinity });
  for await (const line of lines) {
    if (!line.includes("<Record ")) continue;
    const type = /type="([^"]+)"/.exec(line)?.[1];
    const rule = HEALTH[type];
    if (!rule) continue;
    const startText = /startDate="([^"]+)"/.exec(line)?.[1] ?? "";
    const start = Date.parse(startText.replace(" ", "T").replace(/ ([+-]\d{4})$/, "$1"));
    if (!(start >= since)) continue;
    const [key, how] = rule;
    let value = Number(/value="([^"]+)"/.exec(line)?.[1]);
    if (how === "sleep") {
      if (!/Asleep/.test(line)) continue;
      const end = Date.parse((/endDate="([^"]+)"/.exec(line)?.[1] ?? "").replace(" ", "T").replace(/ ([+-]\d{4})$/, "$1"));
      value = (end - start) / 3_600_000;
    }
    if (!Number.isFinite(value)) continue;
    const day = startText.slice(0, 10); // the day where it happened (its own time zone)
    const d = days.get(day) ?? {};
    const cur = d[key] ?? { sum: 0, n: 0 };
    d[key] = { sum: cur.sum + value, n: cur.n + 1 };
    days.set(day, d);
  }
  const items = [];
  for (const [day, d] of [...days].sort()) {
    const meta = {};
    const said = [];
    for (const [type, [key, how, label]] of Object.entries(HEALTH)) {
      void type;
      if (!d[key]) continue;
      const v = how === "avg" ? d[key].sum / d[key].n : d[key].sum;
      meta[key] = Math.round(v * 10) / 10;
      said.push(`${meta[key]} ${label}`);
    }
    items.push({ ref: `day:${day}`, title: `Saúde ${day}`, body: said.join(", "), at: `${day}T00:00:00Z`, meta: { type: "day", ...meta } });
  }
  return { source: "health", items };
}

// ---- only on a Mac ------------------------------------------------------------------

const HOME = os.homedir();
export const MAC_DB = {
  notes: path.join(HOME, "Library/Group Containers/group.com.apple.notes/NoteStore.sqlite"),
  calendar: path.join(HOME, "Library/Group Containers/group.com.apple.calendar/Calendar.sqlitedb"),
  contacts: path.join(HOME, "Library/Application Support/AddressBook/AddressBook-v22.abcddb"),
  messages: path.join(HOME, "Library/Messages/chat.db"),
};

/** Rows of a read-only query, by the system's sqlite3. */
export async function query(db, sql, exec = run) {
  try {
    const { stdout } = await exec("sqlite3", ["-readonly", "-json", db, sql], { maxBuffer: 64 * 1024 * 1024 });
    return stdout.trim() ? JSON.parse(stdout) : [];
  } catch (e) {
    const why = String(e?.stderr || e?.message || e);
    const said = /authorization|not permitted|unable to open/i.test(why) ? "dá à app acesso total ao disco (Definições do Sistema → Privacidade)" : why.slice(0, 200);
    throw new Error(said, { cause: e });
  }
}

/** A note's text: ZDATA is gzip'd protobuf; the text is what is left without control bytes. */
export function noteText(hex) {
  if (!hex) return "";
  try {
    const raw = gunzipSync(Buffer.from(hex, "hex")).toString("utf8");
    return raw
      .replace(/<[^>]+>/g, " ")
      // eslint-disable-next-line no-control-regex -- the protobuf's own bytes, between the words
      .replace(/[\x00-\x09\x0b\x0c\x0e-\x1f\x7f-\x9f\ufffd]+/g, " ")
      .replace(/ {2,}/g, " ")
      .trim()
      .slice(0, MAX_BODY);
  } catch {
    return "";
  }
}

export const mapNote = (r) => ({
  ref: r.id,
  title: r.title || "(sem título)",
  body: noteText(r.data),
  at: fromApple(r.modified),
});

export const mapEvent = (r) => ({
  ref: `${r.uuid}:${r.start}`,
  title: r.summary,
  body: r.description || "",
  at: fromApple(r.start),
  ends_at: fromApple(r.end),
  meta: { calendar: r.calendar || "", location: r.location || "", all_day: Boolean(r.all_day) },
});

export const mapContact = (r) => ({
  ref: r.uid || String(r.pk),
  title: [r.first, r.last].filter(Boolean).join(" ") || r.org || "",
  body: [r.org, r.job, r.emails, r.phones].filter(Boolean).join(" · "),
  people: String(r.emails || "").split(",").filter(Boolean),
  meta: { org: r.org || "" },
});

export const mapMessage = (r) => ({
  ref: String(r.id),
  title: r.chat || r.handle || "iMessage",
  body: String(r.text || "").slice(0, 8000),
  who: r.from_me ? "eu" : r.handle || "",
  at: fromApple(Number(r.date) / 1e9), // nanoseconds since 2001
  meta: { chat: r.chat || "" },
});

export const mac = {
  async notes(exec) {
    const rows = await query(
      MAC_DB.notes,
      `SELECT n.ZIDENTIFIER AS id, COALESCE(n.ZTITLE1, n.ZTITLE, '') AS title,
              COALESCE(n.ZMODIFICATIONDATE1, n.ZMODIFICATIONDATE, 0) AS modified, hex(d.ZDATA) AS data
       FROM ZICCLOUDSYNCINGOBJECT n JOIN ZICNOTEDATA d ON d.ZNOTE = n.Z_PK
       WHERE COALESCE(n.ZMARKEDFORDELETION, 0) = 0 ORDER BY modified DESC LIMIT ${MAX_FILES}`,
      exec,
    );
    return { source: "notes", items: rows.map(mapNote) };
  },
  async calendar(exec, now = Date.now()) {
    const from = now / 1000 - APPLE_EPOCH - 7 * 86_400;
    const to = now / 1000 - APPLE_EPOCH + 60 * 86_400;
    const rows = await query(
      MAC_DB.calendar,
      `SELECT ci.UUID AS uuid, ci.summary, ci.description, ci.start_date AS start, ci.end_date AS end,
              ci.all_day, c.title AS calendar, l.title AS location
       FROM CalendarItem ci JOIN Calendar c ON ci.calendar_id = c.ROWID
       LEFT JOIN Location l ON l.ROWID = ci.location_id
       WHERE ci.start_date BETWEEN ${from} AND ${to} AND ci.summary IS NOT NULL AND ci.hidden = 0
       ORDER BY ci.start_date LIMIT ${MAX_FILES}`,
      exec,
    );
    return { source: "calendar", items: rows.map(mapEvent) };
  },
  async contacts(exec) {
    const rows = await query(
      MAC_DB.contacts,
      `SELECT r.Z_PK AS pk, r.ZUNIQUEID AS uid, r.ZFIRSTNAME AS first, r.ZLASTNAME AS last,
              r.ZORGANIZATION AS org, r.ZJOBTITLE AS job,
              (SELECT group_concat(ZADDRESS) FROM ZABCDEMAILADDRESS WHERE ZOWNER = r.Z_PK) AS emails,
              (SELECT group_concat(ZFULLNUMBER) FROM ZABCDPHONENUMBER WHERE ZOWNER = r.Z_PK) AS phones
       FROM ZABCDRECORD r
       WHERE r.ZFIRSTNAME IS NOT NULL OR r.ZLASTNAME IS NOT NULL OR r.ZORGANIZATION IS NOT NULL
       LIMIT ${MAX_FILES * 5}`,
      exec,
    );
    return { source: "contacts", items: rows.map(mapContact) };
  },
  async imessage(exec, now = Date.now()) {
    const since = (now / 1000 - APPLE_EPOCH - DAYS * 86_400) * 1e9;
    const rows = await query(
      MAC_DB.messages,
      `SELECT m.ROWID AS id, m.text, m.date, m.is_from_me AS from_me, h.id AS handle,
              COALESCE(NULLIF(c.display_name, ''), c.chat_identifier) AS chat
       FROM message m LEFT JOIN handle h ON h.ROWID = m.handle_id
       LEFT JOIN chat_message_join j ON j.message_id = m.ROWID LEFT JOIN chat c ON c.ROWID = j.chat_id
       WHERE m.text IS NOT NULL AND m.date > ${since} ORDER BY m.date DESC LIMIT ${MAX_FILES}`,
      exec,
    );
    return { source: "messages", items: rows.map(mapMessage) };
  },
  async music(exec = run, now = Date.now()) {
    // the tracks played in the last DAYS days, one Apple event per property (fast on big libraries)
    const script = `tell application "Music"
      set p to library playlist 1
      set ns to name of every track of p
      set ars to artist of every track of p
      set pds to played date of every track of p
    end tell
    set out to ""
    repeat with i from 1 to count of ns
      set d to item i of pds
      if d is not missing value then
        set ago to ((current date) - d) as integer
        if ago < ${DAYS} * days then set out to out & (item i of ns) & "|||" & (item i of ars) & "|||" & ago & linefeed
      end if
    end repeat
    return out`;
    const { stdout } = await exec("osascript", ["-e", script], { maxBuffer: 16 * 1024 * 1024 });
    const items = String(stdout)
      .split("\n")
      .filter(Boolean)
      .map((line) => {
        const [name, artist, ago] = line.split("|||"); // seconds since it was played
        return { ref: `${name}:${artist}`, title: `${name} — ${artist}`, who: artist, at: iso(now - Number(ago) * 1000) };
      });
    return { source: "music", items };
  },
};

/** Which reader each device connector uses; `pick`: what the user chooses first. */
export const READERS = {
  obsidian: { pick: "folder", read: (opt) => obsidian(opt.folder) },
  whatsapp: { pick: "folder", read: (opt) => whatsapp(opt.folder) },
  apple_health: { pick: "file", read: (opt) => appleHealth(opt.folder) },
  apple_notes: { mac: true, read: () => mac.notes() },
  apple_calendar: { mac: true, read: () => mac.calendar() },
  apple_contacts: { mac: true, read: () => mac.contacts() },
  imessage: { mac: true, read: () => mac.imessage() },
  apple_music: { mac: true, read: () => mac.music() },
};
