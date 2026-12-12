/**
 * Read an answer out loud with the browser's own voice (speechSynthesis):
 * free, offline, no key. One at a time: speaking a new text stops the last.
 */

/** Markdown as it would be read: no symbols, links as their text, code blocks skipped. */
export function plainText(markdown: string): string {
  return markdown
    .replace(/```[\s\S]*?```/g, " (código) ")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/!\[[^\]]*\]\([^)]*\)/g, "")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/^\s{0,3}(#{1,6}|>|[-*+]|\d+\.)\s+/gm, "")
    .replace(/[*_~|]+/g, "")
    .replace(/\n{2,}/g, ".\n")
    .trim();
}

function voice(): SpeechSynthesisVoice | undefined {
  const voices = speechSynthesis.getVoices();
  return (
    voices.find((v) => v.lang === "pt-PT") ??
    voices.find((v) => v.lang.startsWith("pt")) ??
    undefined
  );
}

export const canSpeak = () => typeof window !== "undefined" && "speechSynthesis" in window;

/** Speak `markdown`; `onEnd` runs when it finishes or is stopped. */
export function speak(markdown: string, onEnd: () => void): void {
  speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(plainText(markdown));
  u.lang = "pt-PT";
  const v = voice();
  if (v) u.voice = v;
  u.onend = onEnd;
  u.onerror = onEnd;
  speechSynthesis.speak(u);
}

export function stopSpeaking(): void {
  if (canSpeak()) speechSynthesis.cancel();
}
