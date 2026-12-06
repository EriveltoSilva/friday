// The voice models for the offline classic voice (and the wake word, later): speech to
// text, the voice detector and the voice. Each file is pinned to one commit and checked
// by its SHA-256, so what runs is exactly what was reviewed.
//
//   status(root)                          -> { ready, bytes, have }
//   download(root, { onProgress, signal }) fetches what is missing, then writes ready.json
//
// Downloads resume where they stopped (HTTP Range on a .part file), are retried a few
// times, and check the free disk space first. A file only takes its real name after its
// checksum matched, and ready.json is written only when every file is in place.
// Errors carry a `code`: disk | checksum | network | aborted.
//
// Sources (all public):
//   Parakeet TDT 0.6B v3 int8 (NVIDIA, CC-BY-4.0, 25 languages incl. Portuguese),
//     the sherpa-onnx export: huggingface.co/csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8
//   Silero VAD (MIT): github.com/k2-fsa/sherpa-onnx/releases/tag/asr-models
//   Piper pt_PT "tugão" medium (the sherpa-onnx export, with the espeak-ng data Portuguese needs):
//     huggingface.co/csukuangfj/vits-piper-pt_PT-tugao-medium
import { createHash } from "node:crypto";
import { createReadStream } from "node:fs";
import fs from "node:fs/promises";
import path from "node:path";
import { pipeline } from "node:stream/promises";

const PARAKEET =
  "https://huggingface.co/csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8/resolve/ed5d745623472f97cfc2e6c2916ee248798fc5a8/";
const PIPER = "https://huggingface.co/csukuangfj/vits-piper-pt_PT-tugao-medium/resolve/612042d3d5a504d6c65080b1b2b2f7981b831954/";
const SILERO = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/";

export const BUNDLE = {
  id: "baio-voice-1", // a new set of files: a new id, so the old ready.json no longer counts
  files: [
    { path: "asr/encoder.int8.onnx", url: `${PARAKEET}encoder.int8.onnx`, size: 652282294, sha256: "1afbe69c1ffdabee94755f42e4daf1d93549131a3da11356bda84fcef0f2c479" },
    { path: "asr/decoder.int8.onnx", url: `${PARAKEET}decoder.int8.onnx`, size: 11845274, sha256: "0222a86147299d4dee90edf95b6d13827edb42ad8b7c9cf0b2582f030937c0b5" },
    { path: "asr/joiner.int8.onnx", url: `${PARAKEET}joiner.int8.onnx`, size: 6355277, sha256: "cbd02f3696e9944970111fb439d9c3fd365a80374565f13f2b9c7007d253fc98" },
    { path: "asr/tokens.txt", url: `${PARAKEET}tokens.txt`, size: 93939, sha256: "d58544679ea4bc6ac563d1f545eb7d474bd6cfa467f0a6e2c1dc1c7d37e3c35d" },
    { path: "vad/silero_vad.onnx", url: `${SILERO}silero_vad.onnx`, size: 643854, sha256: "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6" },
    { path: "tts/pt_PT-tugao-medium.onnx", url: `${PIPER}pt_PT-tugao-medium.onnx`, size: 63201425, sha256: "0d922da6f6fd87f981bb05fa8f698a1af6fc5c9366c212cdeb36a0f04c3c056d" },
    { path: "tts/tokens.txt", url: `${PIPER}tokens.txt`, size: 954, sha256: "620e1aecf1a68fea3ba5850d137b0138fa2037c9b372dad13b95a2a215d0849a" },
    { path: "tts/espeak-ng-data/intonations", url: `${PIPER}espeak-ng-data/intonations`, size: 2040, sha256: "3f8af65fd3eda9759a10f021d61361c120871f463515229c925995c7f90918cc" },
    { path: "tts/espeak-ng-data/phondata", url: `${PIPER}espeak-ng-data/phondata`, size: 550424, sha256: "4e0288957874029a8c3c9f41a8f517ad4bf18127046decbdd4b9d1d6807ce3a3" },
    { path: "tts/espeak-ng-data/phonindex", url: `${PIPER}espeak-ng-data/phonindex`, size: 39074, sha256: "3ca7b8fa3b42624e4b0f152707e7a39245fce569aa99ea47c055d9e622fcf0c4" },
    { path: "tts/espeak-ng-data/phontab", url: `${PIPER}espeak-ng-data/phontab`, size: 55796, sha256: "886f3fa402cb0ba73d483aa8ad000af47a6b7cc06293c75a97913fba68a530f6" },
    { path: "tts/espeak-ng-data/pt_dict", url: `${PIPER}espeak-ng-data/pt_dict`, size: 67817, sha256: "7e8398f15fa4a21db39a213381f28ec0d302b22663c644e865abb61a09c1b004" },
    { path: "tts/espeak-ng-data/lang/roa/pt", url: `${PIPER}espeak-ng-data/lang/roa/pt`, size: 95, sha256: "a44060072f790e41912c57b7d52f7b6438c4383e0dabdb052f6fdb7aacc23493" },
  ],
};

const READY = "ready.json";
const SLACK = 50e6; // free space to leave beyond what the files need

export const totalBytes = (bundle = BUNDLE) => bundle.files.reduce((n, f) => n + f.size, 0);

class ModelError extends Error {
  constructor(code, message) {
    super(message);
    this.code = code;
  }
}

/** Downloaded and checked? (ready.json names this bundle and every file has its size.) */
export async function status(root, bundle = BUNDLE) {
  const bytes = totalBytes(bundle);
  let have = 0;
  for (const f of bundle.files) have += await sizeOf(path.join(root, f.path), f.size);
  try {
    const ready = JSON.parse(await fs.readFile(path.join(root, READY), "utf8"));
    if (ready.id === bundle.id && have === bytes) return { ready: true, bytes, have };
  } catch {
    // not downloaded yet
  }
  return { ready: false, bytes, have };
}

/** Bytes of a file (or of its .part), at most `cap`; 0 when there is none. */
async function sizeOf(file, cap) {
  for (const p of [file, `${file}.part`]) {
    try {
      return Math.min((await fs.stat(p)).size, cap);
    } catch {
      // try the next
    }
  }
  return 0;
}

async function sha256(file) {
  const hash = createHash("sha256");
  await pipeline(createReadStream(file), hash);
  return hash.digest("hex");
}

/**
 * Fetch every missing file, check it, then write ready.json. `onProgress({ done, total })`
 * is called often (throttle it in the caller).
 */
export async function download(root, { bundle = BUNDLE, onProgress = () => {}, signal, fetchImpl = fetch, retries = 3, retryMs = 2000 } = {}) {
  await fs.mkdir(root, { recursive: true });
  const total = totalBytes(bundle);
  let done = 0;
  for (const f of bundle.files) done += await sizeOf(path.join(root, f.path), f.size);
  const free = await fs.statfs(root).catch(() => null);
  if (free && free.bavail * free.bsize < total - done + SLACK) {
    throw new ModelError("disk", `Falta espaço em disco: a voz local precisa de ${Math.round(total / 1e6)} MB.`);
  }
  onProgress({ done, total });

  for (const f of bundle.files) {
    const final = path.join(root, f.path);
    const part = `${final}.part`;
    await fs.mkdir(path.dirname(final), { recursive: true });
    const have = await fs.stat(final).then((st) => st.size, () => -1);
    if (have === f.size) {
      if ((await sha256(final)) === f.sha256) continue;
      await fs.rm(final, { force: true }); // changed on disk: fetch it again
      done -= f.size;
    }
    for (let attempt = 0; ; attempt++) {
      if (signal?.aborted) throw new ModelError("aborted", "Transferência parada.");
      try {
        done += await fetchInto(f, part, done, total, { onProgress, signal, fetchImpl });
        if ((await sha256(part)) !== f.sha256) {
          await fs.rm(part, { force: true });
          done -= f.size;
          throw new ModelError("checksum", `${f.path} não corresponde ao que era esperado.`);
        }
        await fs.rename(part, final);
        break;
      } catch (e) {
        if (signal?.aborted || e.name === "AbortError") throw new ModelError("aborted", "Transferência parada.");
        if (e.code === "checksum" && attempt >= 1) throw e;
        if (attempt >= retries) throw e.code ? e : new ModelError("network", `Não consegui transferir a voz local (${e.message}).`);
        done = 0;
        for (const g of bundle.files) done += await sizeOf(path.join(root, g.path), g.size);
        await new Promise((r) => setTimeout(r, retryMs * (attempt + 1)));
      }
    }
  }
  await fs.writeFile(path.join(root, READY), JSON.stringify({ id: bundle.id, at: new Date().toISOString() }));
  onProgress({ done: total, total });
}

/**
 * Bring `part` up to the file's size: resume from what is there (Range), or start over
 * when the server sends the whole file. Returns the bytes added.
 */
async function fetchInto(f, part, done, total, { onProgress, signal, fetchImpl }) {
  let start = await sizeOf(part, Infinity);
  if (start > f.size) {
    await fs.rm(part, { force: true });
    start = 0;
  }
  if (start === f.size) return 0;
  const res = await fetchImpl(f.url, { headers: start ? { Range: `bytes=${start}-` } : {}, signal, redirect: "follow" });
  if (res.status === 416) {
    await fs.rm(part, { force: true }); // what is there can't be resumed
    throw new ModelError("network", "o servidor recusou retomar");
  }
  if (!res.ok || !res.body) throw new ModelError("network", `HTTP ${res.status}`);
  const resuming = res.status === 206 && start > 0;
  let added = resuming ? 0 : -start; // a full answer replaces what was there
  const out = await fs.open(part, resuming ? "a" : "w");
  try {
    // each piece is written before the next is read: a dropped connection keeps what arrived
    for await (const chunk of res.body) {
      await out.write(chunk);
      added += chunk.length;
      onProgress({ done: done + added, total });
    }
  } finally {
    await out.close();
  }
  if ((await sizeOf(part, Infinity)) !== f.size) throw new ModelError("network", "a transferência acabou antes do fim");
  return added;
}

/** Where each model's files are, for the local voice. */
export function paths(root) {
  const at = (p) => path.join(root, p);
  return {
    asr: { encoder: at("asr/encoder.int8.onnx"), decoder: at("asr/decoder.int8.onnx"), joiner: at("asr/joiner.int8.onnx"), tokens: at("asr/tokens.txt") },
    vad: at("vad/silero_vad.onnx"),
    tts: { model: at("tts/pt_PT-tugao-medium.onnx"), tokens: at("tts/tokens.txt"), dataDir: at("tts/espeak-ng-data") },
  };
}
