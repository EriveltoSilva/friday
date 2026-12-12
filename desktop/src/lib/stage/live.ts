/**
 * Opening a Gemini Live session for the voice client (lib/common/voice/live.ts),
 * which imports nothing: this app has @google/genai, so it connects here.
 */

import type { LiveCallbacks, LiveMessage, LiveSession } from "@/lib/common/voice/live";

export * from "@/lib/common/voice/live";

export async function connectGemini(
  token: string,
  model: string,
  handle: string | null,
  callbacks: LiveCallbacks,
): Promise<LiveSession> {
  const { GoogleGenAI, Modality } = await import("@google/genai");
  const ai = new GoogleGenAI({ apiKey: token, httpOptions: { apiVersion: "v1beta" } });
  const session = await ai.live.connect({
    model,
    // everything else (persona, voice, tools...) is locked into the token by the backend
    config: { responseModalities: [Modality.AUDIO], sessionResumption: handle ? { handle } : {} },
    callbacks: {
      onmessage: (m) => callbacks.onmessage(m as LiveMessage),
      onerror: (e) => callbacks.onerror(String(e?.message ?? e)),
      onclose: (e) => callbacks.onclose(`${e.code} ${e.reason}`.trim()),
    },
  });
  return {
    sendRealtimeInput: (input) => session.sendRealtimeInput(input),
    // our answers are a subset of its FunctionResponse (scheduling as a string, not its enum)
    sendToolResponse: (answer) => session.sendToolResponse(answer as never),
    close: () => session.close(),
  };
}
