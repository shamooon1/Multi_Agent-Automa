import assert from "node:assert/strict";
import test from "node:test";

import {
  buildEngineForwardHeaders,
  evaluateEngineProxyRequest,
  isForwardedMethod,
  isValidEnginePath,
  resolveEngineUserId,
  sanitizeUpstreamResponseHeaders,
} from "./engineProxy.mjs";

const session = { user: { id: "demo-user", email: "demo@example.com" } };
const token = "internal-test-token";

test("rejects unauthenticated requests", () => {
  const decision = evaluateEngineProxyRequest({
    method: "GET",
    session: null,
    internalToken: token,
    path: ["connections"],
  });

  assert.equal(decision.status, 401);
  assert.equal(decision.error, "Authentication required");
});

test("returns 503 when the internal token is absent", () => {
  const decision = evaluateEngineProxyRequest({
    method: "GET",
    session,
    internalToken: "",
    path: ["connections"],
  });

  assert.equal(decision.status, 503);
  assert.equal(decision.error, "Engine proxy is not configured");
});

test("forwards the server-side user id and internal token only in headers", () => {
  const decision = evaluateEngineProxyRequest({
    method: "POST",
    session,
    internalToken: token,
    path: ["plan-runs"],
  });

  assert.equal(decision.error, undefined);
  assert.equal(decision.userId, "demo-user");

  const headers = buildEngineForwardHeaders({
    internalToken: decision.internalToken,
    userId: decision.userId,
    contentType: "application/json",
  });

  assert.equal(headers["X-Engine-Token"], token);
  assert.equal(headers["X-Engine-User-Id"], "demo-user");
  assert.equal(headers["Content-Type"], "application/json");
});

test("falls back to the session email when no id is present", () => {
  assert.equal(
    resolveEngineUserId({ user: { email: "person@example.com" } }),
    "person@example.com",
  );
});

test("rejects missing, empty, and traversal paths", () => {
  assert.equal(isValidEnginePath([]), false);
  assert.equal(isValidEnginePath(["connections"]), true);
  assert.equal(isValidEnginePath(["..", "secrets"]), false);
  assert.equal(isValidEnginePath(["."]), false);
  assert.equal(isValidEnginePath([""]), false);
});

test("rejects unsupported methods", () => {
  assert.equal(isForwardedMethod("DELETE"), false);
  const decision = evaluateEngineProxyRequest({
    method: "DELETE",
    session,
    internalToken: token,
    path: ["connections"],
  });
  assert.equal(decision.status, 405);
});

test("never copies the internal token into browser response headers", () => {
  const headers = sanitizeUpstreamResponseHeaders(
    new Headers({
      "content-type": "application/json",
      "x-engine-token": token,
      "x-engine-user-id": "demo-user",
    }),
  );

  assert.deepEqual(headers, { "Content-Type": "application/json" });
  assert.equal(JSON.stringify(headers).includes(token), false);
});
