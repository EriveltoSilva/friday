import assert from "node:assert/strict";
import { test } from "node:test";

import { lastError, redact, rememberError } from "./errors.ts";

test("secrets never stay in an error", () => {
  const raw =
    "falhou Bearer abc.def-123 para ana.silva@bancobai.ao com eyJhbGc.eyJzdWI.sig ?token=xyz&x=1 conta 0040 0000 1234 5678 AIzaSyA1234567890abcdef";
  const out = redact(raw);
  for (const secret of ["abc.def-123", "ana.silva", "eyJhbGc", "xyz", "1234 5678", "AIzaSy"]) assert.ok(!out.includes(secret), secret);
  assert.ok(out.includes("?token=[apagado]&x=1"));
});

test("the last error is kept for copying", () => {
  const store = new Map<string, string>();
  (globalThis as { localStorage?: unknown }).localStorage = {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => store.set(k, v),
  };
  assert.equal(lastError(), "");
  rememberError("o servidor respondeu 502 a rui@x.ao", "conversa");
  assert.match(lastError(), /^BAIO · .+ · conversa\no servidor respondeu 502 a \[email\]$/);
});
