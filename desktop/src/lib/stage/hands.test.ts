import assert from "node:assert/strict";
import { test } from "node:test";

import { isRockPose } from "./hands.ts";

test("🤘: index and pinky out, middle and ring folded", () => {
  assert.equal(isRockPose([true, false, false, true]), true);
});

test("not 🤘: ✌, an open hand, a fist, a pointing finger", () => {
  assert.equal(isRockPose([true, true, false, false]), false);
  assert.equal(isRockPose([true, true, true, true]), false);
  assert.equal(isRockPose([false, false, false, false]), false);
  assert.equal(isRockPose([true, false, false, false]), false);
});
