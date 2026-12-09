/**
 * Put the BAIO's styles in the page, once (two web parts on a page share them).
 * The CSS is built by `npm run css` (scripts/build-css.mjs) into generated.ts.
 */

import css from "./generated";

const ID = "baio-styles";

export function injectStyles(): void {
  if (document.getElementById(ID)) return;
  const style = document.createElement("style");
  style.id = ID;
  style.textContent = css;
  document.head.appendChild(style);
}
