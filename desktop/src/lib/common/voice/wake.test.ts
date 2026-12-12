import assert from "node:assert/strict";
import { test } from "node:test";

import { cleanWakeName, edits, wakeFrom } from "./wake.ts";

test("a greeting and the name wake it, with what came after", () => {
  assert.deepEqual(wakeFrom("Olá BAIO, abre o relatório."), { rest: "abre o relatório." });
  assert.deepEqual(wakeFrom("ei baio"), { rest: "" });
  assert.deepEqual(wakeFrom("Então, olá Bayo que horas são?"), { rest: "que horas são?" }); // misheard by one letter
  assert.deepEqual(wakeFrom("olá bai o, liga-me"), { rest: "liga-me" }); // split in two
  assert.deepEqual(wakeFrom("Olá vai. Quero saber o saldo"), { rest: "Quero saber o saldo" }); // b/v, as Parakeet heard it
  assert.deepEqual(wakeFrom("Hey Sexta-feira", "Sexta"), { rest: "feira" });
});

test("the name alone, or a greeting later in the sentence, does not", () => {
  assert.equal(wakeFrom("o BAIO é ótimo"), null);
  assert.equal(wakeFrom("BAIO abre isto"), null);
  assert.equal(wakeFrom("ontem disse à Ana olá BAIO"), null);
  assert.equal(wakeFrom("olá Caio"), null); // the first letter must match
  assert.equal(wakeFrom("olá. BAIO"), null);
  assert.equal(wakeFrom("olá Bairro"), null);
});

test("a typed wake name", () => {
  assert.deepEqual(cleanWakeName("sexta"), { name: "Sexta" });
  assert.deepEqual(cleanWakeName("olá BAIO"), { name: "BAIO" });
  assert.deepEqual(cleanWakeName(""), { name: "BAIO" });
  for (const bad of ["dois nomes", "R2D2", "Ana", "Alexa", "obrigado", "a".repeat(21)]) {
    assert.ok("why" in cleanWakeName(bad), bad);
  }
  assert.equal(edits("baio", "bayo"), 1);
});
