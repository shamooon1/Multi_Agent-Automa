import test from "node:test";
import assert from "node:assert/strict";

import { isEngineOrchestrationEnabled } from "./orchestrationMode.mjs";

test("engine orchestration is disabled when the flag is absent", () => {
  assert.equal(isEngineOrchestrationEnabled(undefined), false);
});

test("engine orchestration is disabled for false-like values", () => {
  for (const value of ["false", "", "1", "TRUE", true, false]) {
    assert.equal(isEngineOrchestrationEnabled(value), false, String(value));
  }
});

test("engine orchestration is enabled only for the literal true string", () => {
  assert.equal(isEngineOrchestrationEnabled("true"), true);
});
