import assert from "node:assert/strict";
import { test } from "node:test";

import { matchRoute } from "./route-paths.ts";

test("the web app's paths, with their params", () => {
  assert.deepEqual(matchRoute("/"), { name: "home", params: {} });
  assert.deepEqual(matchRoute("/hoje"), { name: "today", params: {} });
  assert.deepEqual(matchRoute("/chat/42"), { name: "chat", params: { id: "42" } });
  assert.deepEqual(matchRoute("/projeto/a%20b/"), { name: "project", params: { id: "a b" } });
});

test("a path the app doesn't have", () => {
  assert.equal(matchRoute("/nada"), null);
  assert.equal(matchRoute("/chat"), null);
  assert.equal(matchRoute("/chat/1/2"), null);
});
