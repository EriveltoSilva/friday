import assert from "node:assert/strict";
import { mkdtemp, mkdir, writeFile, rm } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { gzipSync } from "node:zlib";
import {
  appleHealth, frontMatter, fromApple, mac, mapContact, mapEvent, mapMessage, noteText, obsidian, parseChat, query, whatsapp,
} from "./readers.mjs";

async function tmp(files) {
  const dir = await mkdtemp(path.join(os.tmpdir(), "baio-conn-"));
  for (const [name, text] of Object.entries(files)) {
    await mkdir(path.dirname(path.join(dir, name)), { recursive: true });
    await writeFile(path.join(dir, name), text);
  }
  return dir;
}

test("obsidian: notes with their front matter, hidden folders skipped", async () => {
  const dir = await tmp({
    "Plano.md": "---\ntitle: Plano 2027\ntags: banco\n---\nObjetivos do ano.",
    "sub/ideia.txt": "uma ideia",
    ".obsidian/workspace.md": "interno",
    "foto.png": "x",
  });
  try {
    const { source, items } = await obsidian(dir);
    assert.equal(source, "notes");
    const byRef = Object.fromEntries(items.map((i) => [i.ref, i]));
    assert.deepEqual(Object.keys(byRef).sort(), ["Plano.md", "sub/ideia.txt"]);
    assert.equal(byRef["Plano.md"].title, "Plano 2027");
    assert.equal(byRef["Plano.md"].body, "Objetivos do ano.");
    assert.equal(byRef["Plano.md"].meta.tags, "banco");
    assert.equal(byRef["sub/ideia.txt"].title, "ideia");
  } finally {
    await rm(dir, { recursive: true });
  }
  assert.deepEqual(frontMatter("sem nada").meta, {});
});

test("whatsapp: Android pt, iOS and US exports, one item per chat and day", async () => {
  const lines = parseChat(
    "05/12/2026, 10:30 - Ana: Bom dia\ncontinua aqui\n[05/12/26, 22:15:03] Rui: Até amanhã\n12/25/24, 9:05 PM - Bob: Hi\nMensagens cifradas",
  );
  assert.equal(lines.length, 3);
  assert.equal(lines[0].text, "Bom dia\ncontinua aqui");
  assert.equal(lines[0].at.getMonth(), 11);
  assert.equal(lines[1].at.getHours(), 22);
  assert.equal(lines[2].at.getDate(), 25);
  assert.equal(lines[2].at.getHours(), 21);
  const dir = await tmp({ "Conversa do WhatsApp com Ana.txt": "05/12/2026, 10:30 - Ana: Olá\n05/12/2026, 10:31 - Eu: Olá Ana" });
  try {
    const { items } = await whatsapp(dir);
    assert.equal(items.length, 1);
    assert.equal(items[0].title, "WhatsApp: Ana");
    assert.deepEqual(items[0].people, ["Ana", "Eu"]);
    assert.equal(items[0].body, "Ana: Olá\nEu: Olá Ana");
  } finally {
    await rm(dir, { recursive: true });
  }
});

test("apple health: the export summed per day", async () => {
  const now = Date.parse("2026-12-06T12:00:00Z");
  const xml = [
    '<Record type="HKQuantityTypeIdentifierStepCount" startDate="2026-12-05 08:00:00 +0100" value="4000"/>',
    '<Record type="HKQuantityTypeIdentifierStepCount" startDate="2026-12-05 18:00:00 +0100" value="5000"/>',
    '<Record type="HKQuantityTypeIdentifierRestingHeartRate" startDate="2026-12-05 07:00:00 +0100" value="60"/>',
    '<Record type="HKQuantityTypeIdentifierRestingHeartRate" startDate="2026-12-05 19:00:00 +0100" value="64"/>',
    '<Record type="HKCategoryTypeIdentifierSleepAnalysis" startDate="2026-12-05 00:00:00 +0100" endDate="2026-12-05 07:30:00 +0100" value="HKCategoryValueSleepAnalysisAsleepCore"/>',
    '<Record type="HKCategoryTypeIdentifierSleepAnalysis" startDate="2026-12-05 07:30:00 +0100" endDate="2026-12-05 08:00:00 +0100" value="HKCategoryValueSleepAnalysisAwake"/>',
    '<Record type="HKQuantityTypeIdentifierStepCount" startDate="2025-01-01 08:00:00 +0100" value="1"/>',
    '<Record type="HKQuantityTypeIdentifierBodyMass" startDate="2026-12-05 08:00:00 +0100" value="80"/>',
  ].join("\n");
  const dir = await tmp({ "export.xml": xml });
  try {
    const { source, items } = await appleHealth(path.join(dir, "export.xml"), now);
    assert.equal(source, "health");
    assert.equal(items.length, 1);
    assert.equal(items[0].meta.steps, 9000);
    assert.equal(items[0].meta.resting_hr, 62);
    assert.equal(items[0].meta.sleep_h, 7.5);
    assert.match(items[0].body, /9000 passos/);
  } finally {
    await rm(dir, { recursive: true });
  }
});

test("mac: rows mapped, notes unzipped, access said plainly", async () => {
  assert.equal(fromApple(0), "2001-01-01T00:00:00.000Z");
  const hex = gzipSync(Buffer.from("\x08\x01Lista de compras\x12pão")).toString("hex");
  assert.equal(noteText(hex), "Lista de compras pão");
  assert.equal(noteText("zz"), "");
  assert.equal(mapEvent({ uuid: "U", start: 0, end: 3600, summary: "Comité", calendar: "Trabalho" }).ends_at, "2001-01-01T01:00:00.000Z");
  assert.deepEqual(mapContact({ pk: 1, first: "Ana", emails: "a@b.ao,c@d.ao" }).people, ["a@b.ao", "c@d.ao"]);
  assert.equal(mapMessage({ id: 9, text: "Olá", date: 1e9, from_me: 1 }).who, "eu");

  const rows = [{ id: "N1", title: "Compras", modified: 0, data: hex }];
  const exec = async (cmd, args) => {
    assert.equal(cmd, "sqlite3");
    assert.deepEqual(args.slice(0, 2), ["-readonly", "-json"]);
    return { stdout: JSON.stringify(rows) };
  };
  const notes = await mac.notes(exec);
  assert.equal(notes.items[0].body, "Lista de compras pão");
  for (const read of [mac.calendar, mac.contacts, mac.imessage]) assert.ok(Array.isArray((await read(async () => ({ stdout: "" }))).items));
  await assert.rejects(
    query("x.db", "SELECT 1", async () => {
      throw Object.assign(new Error("x"), { stderr: "Error: unable to open database" });
    }),
    /acesso total ao disco/,
  );
  const music = await mac.music(async () => ({ stdout: "Mona Ki Ngi Xica|||Bonga|||3600\n" }), Date.parse("2026-12-06T12:00:00Z"));
  assert.equal(music.items[0].title, "Mona Ki Ngi Xica — Bonga");
  assert.equal(music.items[0].at, "2026-12-06T11:00:00.000Z");
});
