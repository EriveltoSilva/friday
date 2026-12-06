// node --test shared/  (Node 22: types are stripped). The parts that need no audio device.
import assert from "node:assert/strict";
import { test } from "node:test";

import { classify, failureLine, LiveVoice, type LiveMessage, type ToolAnswer } from "./live.ts";

test("failures are classified by their words", () => {
  assert.equal(classify("NotAllowedError Permission denied"), "mic");
  assert.equal(classify("RESOURCE_EXHAUSTED: quota exceeded"), "quota");
  assert.equal(classify("falta a GEMINI_API_KEY no backend/.env"), "key");
  assert.equal(classify("erro 500"), "network"); // the server (or the proxy to it) failed
  assert.equal(failureLine("network", "erro 500"), "O servidor do BAIO não respondeu: tenta daqui a pouco.");
  assert.equal(classify("TypeError Failed to fetch"), "network");
  assert.equal(classify("1006 connection closed"), "dropped");
  assert.equal(classify("algo estranho"), "other");
  assert.equal(failureLine("mic", "NotFoundError"), "Não encontrei nenhum microfone.");
  for (const kind of ["key", "quota", "network", "dropped", "mic"] as const) assert.ok(failureLine(kind).length <= 60);
});

function rig(onTool: (name: string, signal: AbortSignal) => Promise<unknown>) {
  const sent: ToolAnswer[][] = [];
  const voice = new LiveVoice({
    getToken: async () => ({ token: "t", model: "m" }),
    connect: async () => {
      throw new Error("not in tests");
    },
    onPresence: () => {},
    onCaption: () => {},
    onStatus: () => {},
    onTool: (name, _args, signal) => onTool(name, signal),
  });
  const inner = voice as unknown as {
    session: unknown;
    slow: Set<string>;
    onMessage: (m: LiveMessage) => void;
  };
  inner.session = {
    sendRealtimeInput: () => {},
    sendToolResponse: (a: { functionResponses: ToolAnswer[] }) => sent.push(a.functionResponses),
    close: () => {},
  };
  inner.slow = new Set(["slow_tool"]);
  return { sent, send: (m: LiveMessage) => inner.onMessage(m) };
}

const tick = () => new Promise((r) => setTimeout(r, 20));

test("quick and slow tools run at once, each group answered together", async () => {
  let release!: () => void;
  const gate = new Promise<void>((r) => (release = r));
  const { sent, send } = rig(async (name) => {
    if (name === "slow_tool") await gate;
    return `${name} ok`;
  });
  send({
    toolCall: {
      functionCalls: [
        { id: "1", name: "a" },
        { id: "2", name: "slow_tool" },
        { id: "3", name: "b" },
      ],
    },
  });
  await tick();
  assert.deepEqual(sent.length, 1); // the quick ones did not wait for the slow one
  assert.deepEqual(sent[0].map((a) => a.id), ["1", "3"]);
  release();
  await tick();
  assert.equal(sent[1][0].id, "2");
  assert.equal(sent[1][0].scheduling, "WHEN_IDLE");
});

test("a cancelled tool is aborted and gets no answer", async () => {
  let aborted = false;
  const { sent, send } = rig(
    (_name, signal) =>
      new Promise((_resolve, reject) =>
        signal.addEventListener("abort", () => {
          aborted = true;
          reject(new Error("aborted"));
        }),
      ),
  );
  send({ toolCall: { functionCalls: [{ id: "9", name: "slow_tool" }] } });
  send({ toolCallCancellation: { ids: ["9"] } });
  await tick();
  assert.ok(aborted);
  assert.equal(sent.length, 0);
});
