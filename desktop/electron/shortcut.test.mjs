import assert from "node:assert/strict";
import { test } from "node:test";
import { combo } from "./shortcut.mjs";

test("the shortcut goes down when all its keys are, and up when one is let go", () => {
  const c = combo("ctrl+alt");
  assert.equal(c.down("Ctrl"), null);
  assert.equal(c.down("AltRight"), "down");
  assert.equal(c.down("A"), null); // already down
  assert.equal(c.up("A"), null);
  assert.equal(c.up("Ctrl"), "up");
  assert.equal(c.up("AltRight"), null);
});

test("letters and other modifiers", () => {
  const c = combo("ctrl+shift+b");
  c.down("CtrlRight");
  c.down("Shift");
  assert.equal(c.down("B"), "down");
  assert.equal(c.up("Shift"), "up");
});
