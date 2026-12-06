// The classic voice on this PC, offline: speech to text with Parakeet, the Silero voice
// detector to keep only the speech (silence and noise make any recogniser invent words)
// and the Piper pt-PT voice. sherpa-onnx runs them in the main process; the page asks
// for them over IPC (main.mjs: voice:local:*). The models come from models.mjs.
//
//   transcribe(root, wav) -> text        a 16 kHz mono 16-bit WAV in
//   speak(root, text) -> wav bytes       Piper's 22 kHz voice out
//
// Each model is loaded on first use and kept (loading Parakeet takes a few seconds).
import { createRequire } from "node:module";
import { paths, status } from "./models.mjs";

const require = createRequire(import.meta.url);
const RATE = 16000;

let sherpa = null; // the native module, loaded only when the local voice is used
let loaded = null; // { root, asr, tts, vadConfig }

function native() {
  if (!sherpa) {
    try {
      sherpa = require("sherpa-onnx-node");
    } catch (e) {
      throw Object.assign(new Error(`a voz local não está disponível neste PC (${e.message})`), { code: "native" });
    }
  }
  return sherpa;
}

async function models(root) {
  if (loaded?.root === root) return loaded;
  if (!(await status(root)).ready) throw Object.assign(new Error("a voz local ainda não foi transferida"), { code: "missing" });
  const s = native();
  const p = paths(root);
  const threads = 2;
  const asr = await s.OfflineRecognizer.createAsync({
    featConfig: { sampleRate: RATE, featureDim: 80 },
    modelConfig: { transducer: p.asr, tokens: p.asr.tokens, modelType: "nemo_transducer", numThreads: threads, provider: "cpu" },
    decodingMethod: "greedy_search",
  });
  const tts = await s.OfflineTts.createAsync({
    model: { vits: p.tts, numThreads: threads, provider: "cpu" },
    maxNumSentences: 1,
  });
  const vadConfig = {
    sileroVad: { model: p.vad, threshold: 0.5, minSpeechDuration: 0.25, minSilenceDuration: 0.4, windowSize: 512 },
    sampleRate: RATE,
    numThreads: 1,
    provider: "cpu",
  };
  loaded = { root, asr, tts, vadConfig };
  return loaded;
}

/** 16-bit PCM WAV bytes -> float samples (16 kHz mono only). */
export function wavToSamples(bytes) {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  let at = 12;
  let rate = 0;
  let channels = 0;
  let bits = 0;
  while (at + 8 <= view.byteLength) {
    const id = String.fromCharCode(...bytes.subarray(at, at + 4));
    const size = view.getUint32(at + 4, true);
    if (id === "fmt ") {
      channels = view.getUint16(at + 10, true);
      rate = view.getUint32(at + 12, true);
      bits = view.getUint16(at + 22, true);
    } else if (id === "data") {
      if (rate !== RATE || channels !== 1 || bits !== 16) throw new Error("o áudio tem de ser WAV de 16 kHz, mono, 16 bits");
      const n = Math.min(size, view.byteLength - at - 8) >> 1;
      const out = new Float32Array(n);
      for (let i = 0; i < n; i++) out[i] = view.getInt16(at + 8 + i * 2, true) / 32768;
      return out;
    }
    at += 8 + size + (size & 1);
  }
  throw new Error("isto não é um ficheiro WAV");
}

/** Float samples -> 16-bit PCM WAV bytes. */
export function samplesToWav(samples, rate) {
  const buf = Buffer.alloc(44 + samples.length * 2);
  buf.write("RIFF", 0);
  buf.writeUInt32LE(36 + samples.length * 2, 4);
  buf.write("WAVEfmt ", 8);
  buf.writeUInt32LE(16, 16);
  buf.writeUInt16LE(1, 20);
  buf.writeUInt16LE(1, 22);
  buf.writeUInt32LE(rate, 24);
  buf.writeUInt32LE(rate * 2, 28);
  buf.writeUInt16LE(2, 32);
  buf.writeUInt16LE(16, 34);
  buf.write("data", 36);
  buf.writeUInt32LE(samples.length * 2, 40);
  for (let i = 0; i < samples.length; i++) buf.writeInt16LE(Math.round(Math.max(-1, Math.min(1, samples[i])) * 32767), 44 + i * 2);
  return buf;
}

/** Only the speech in `samples`, joined (empty when the detector heard none). */
function speechOnly(vadConfig, samples) {
  const vad = new (native().Vad)(vadConfig, 70);
  const window = vadConfig.sileroVad.windowSize;
  const parts = [];
  const take = () => {
    while (!vad.isEmpty()) {
      parts.push(vad.front(false).samples);
      vad.pop();
    }
  };
  for (let i = 0; i + window <= samples.length; i += window) {
    vad.acceptWaveform(samples.subarray(i, i + window));
    take();
  }
  vad.flush();
  take();
  const out = new Float32Array(parts.reduce((n, p) => n + p.length, 0));
  let at = 0;
  for (const p of parts) {
    out.set(p, at);
    at += p.length;
  }
  return out;
}

export async function transcribe(root, wav) {
  const m = await models(root);
  const speech = speechOnly(m.vadConfig, wavToSamples(new Uint8Array(wav)));
  if (speech.length < RATE * 0.3) return "";
  const stream = m.asr.createStream();
  stream.acceptWaveform({ sampleRate: RATE, samples: speech });
  const result = await m.asr.decodeAsync(stream);
  return (result.text || "").trim();
}

export async function speak(root, text) {
  const m = await models(root);
  const audio = await m.tts.generateAsync({ text, sid: 0, speed: 1.0 });
  return samplesToWav(audio.samples, audio.sampleRate);
}
