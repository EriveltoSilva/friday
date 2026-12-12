import assert from "node:assert/strict";
import { test } from "node:test";

import { Vad, toWav } from "./classic.ts";
import { SpeechText, speakable } from "./speech.ts";

function said(...pieces: string[]): string[] {
  const out: string[] = [];
  const s = new SpeechText((x) => out.push(x));
  for (const p of pieces) s.push(p);
  s.flush();
  return out;
}

test("only the prose is said, without markdown", () => {
  assert.equal(speakable("Vê **isto** em [o site](https://x.ao/a) ou https://bai.ao."), "Vê isto em o site ou.");
  assert.equal(speakable("Abre `C:\\pasta\\x.txt` e /home/ana/docs/a.md agora"), "Abre e agora");
  assert.equal(speakable("✅ 🎉"), "");
  assert.deepEqual(
    said("Tens três opções.\n\n- A primeira\n- A segunda\n\n```py\nx = 1\n```\nEscolhe uma.\nFontes: bai.ao"),
    ["Tens três opções.", "Escolhe uma."],
  );
});

test("sentences come out as the answer streams in", () => {
  const out: string[] = [];
  const s = new SpeechText((x) => out.push(x));
  s.push("Olá Ana. Hoje temos");
  assert.deepEqual(out, ["Olá Ana."]);
  s.push(" muito para ver! E depois");
  assert.deepEqual(out, ["Olá Ana.", "Hoje temos muito para ver!"]);
  s.flush();
  assert.equal(out.at(-1), "E depois");
});

test("the first piece is cut early, a run-on sentence in pieces", () => {
  const out = said("Bom dia, aqui está o resumo do relatório, com os números da semana e mais coisas.");
  assert.equal(out[0], "Bom dia, aqui está o resumo do relatório,");
  const long = said("Olá. " + "palavra ".repeat(60));
  assert.ok(long.length >= 3 && long.every((x) => x.length <= 230));
});

const loud = (rms: number) => ({ pcm: new Int16Array(1600), rms });

test("the voice detector finds an utterance and its end", () => {
  const vad = new Vad();
  const events: string[] = [];
  let audio: Int16Array | null = null;
  const feed = (rms: number, n: number) => {
    for (let i = 0; i < n; i++) {
      const ev = vad.feed(loud(rms).pcm, rms);
      if (ev) events.push(ev.kind);
      if (ev?.kind === "end") audio = ev.audio;
    }
  };
  feed(0.005, 20); // the room
  feed(0.1, 10); // speech
  assert.deepEqual(events, ["start"]);
  feed(0.005, Vad.TALK.endQuiet);
  assert.deepEqual(events, ["start", "end"]);
  assert.ok(audio! && audio!.length >= 1600 * 10);

  feed(0.1, 2); // a cough
  feed(0.005, Vad.TALK.endQuiet);
  assert.deepEqual(events, ["start", "end", "start"]); // too short: no utterance
});

test("a louder minimum while it speaks", () => {
  const vad = new Vad();
  vad.min = 0.04;
  for (let i = 0; i < 5; i++) assert.equal(vad.feed(new Int16Array(1600), 0.03), null);
});

test("a WAV header", async () => {
  const wav = toWav(new Int16Array(16000));
  const head = new DataView(await wav.arrayBuffer());
  assert.equal(wav.size, 44 + 32000);
  assert.equal(head.getUint32(24, true), 16000);
});
