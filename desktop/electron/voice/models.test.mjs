// node --test electron/   The model manager, with a fake server.
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { download, status } from "./models.mjs";

const body = (s) => Buffer.from(s);
const sha = (b) => createHash("sha256").update(b).digest("hex");
const A = body("a".repeat(5000));
const B = body("bundle-b");
const bundle = {
  id: "test-1",
  files: [
    { path: "x/a.bin", url: "https://h/a", size: A.length, sha256: sha(A) },
    { path: "b.txt", url: "https://h/b", size: B.length, sha256: sha(B) },
  ],
};

/** A server that serves `files` (and honours Range); `cut` ends one answer early. */
function server(files, { cut = 0 } = {}) {
  const seen = [];
  const fetchImpl = async (url, { headers }) => {
    const data = files[url];
    const range = headers.Range ? Number(headers.Range.match(/bytes=(\d+)-/)[1]) : 0;
    seen.push({ url, range });
    let part = data.subarray(range);
    if (cut && url.endsWith("a")) {
      part = part.subarray(0, cut);
      cut = 0; // only the first time
    }
    return {
      ok: true,
      status: range ? 206 : 200,
      body: (async function* () {
        yield part;
      })(),
    };
  };
  return { fetchImpl, seen };
}

const tmp = () => fs.mkdtemp(path.join(os.tmpdir(), "models-"));

test("downloads, checks and marks the bundle ready", async () => {
  const root = await tmp();
  assert.equal((await status(root, bundle)).ready, false);
  const progress = [];
  const { fetchImpl } = server({ "https://h/a": A, "https://h/b": B });
  await download(root, { bundle, fetchImpl, onProgress: (p) => progress.push(p) });
  const st = await status(root, bundle);
  assert.equal(st.ready, true);
  assert.equal(st.have, A.length + B.length);
  assert.deepEqual(progress.at(-1), { done: st.bytes, total: st.bytes });
  assert.deepEqual(await fs.readFile(path.join(root, "x/a.bin")), A);
});

test("a dropped download resumes where it stopped", async () => {
  const root = await tmp();
  const { fetchImpl, seen } = server({ "https://h/a": A, "https://h/b": B }, { cut: 1200 });
  await download(root, { bundle, fetchImpl, retryMs: 1 });
  assert.deepEqual(
    seen.filter((s) => s.url.endsWith("a")).map((s) => s.range),
    [0, 1200],
  );
  assert.equal((await status(root, bundle)).ready, true);
});

test("a file that doesn't match its checksum is refused", async () => {
  const root = await tmp();
  const { fetchImpl } = server({ "https://h/a": body("b".repeat(5000)), "https://h/b": B });
  await assert.rejects(download(root, { bundle, fetchImpl, retryMs: 1 }), (e) => e.code === "checksum");
  assert.equal((await status(root, bundle)).ready, false);
  await assert.rejects(fs.stat(path.join(root, "x/a.bin")));
});

test("stopping is not an error to retry", async () => {
  const root = await tmp();
  const abort = new AbortController();
  abort.abort();
  const { fetchImpl } = server({ "https://h/a": A, "https://h/b": B });
  await assert.rejects(download(root, { bundle, fetchImpl, signal: abort.signal }), (e) => e.code === "aborted");
});
