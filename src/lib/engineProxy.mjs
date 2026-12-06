/**
 * Pure helpers for the same-origin engine proxy.
 *
 * Keeping the request decisions here makes the proxy contract testable without
 * a running Next.js server or a live Django backend.
 */

export const FORWARDED_METHODS = new Set(["GET", "POST", "PATCH"]);

export function isForwardedMethod(method) {
  return FORWARDED_METHODS.has(method);
}

export function resolveEngineUserId(session) {
  const userId = session?.user?.id ?? session?.user?.email;
  if (userId === undefined || userId === null) return null;
  const value = String(userId).trim();
  return value === "" ? null : value;
}

export function isValidEnginePath(path) {
  return (
    Array.isArray(path) &&
    path.length > 0 &&
    path.every(
      (segment) =>
        typeof segment === "string" &&
        segment !== "" &&
        segment !== "." &&
        segment !== "..",
    )
  );
}

/**
 * Returns `{ status, error }` when the request must be rejected, or
 * `{ userId, internalToken }` when it may be forwarded. The internal token is
 * only ever placed in server-side request headers.
 */
export function evaluateEngineProxyRequest({
  method,
  session,
  internalToken,
  path,
}) {
  if (!isForwardedMethod(method)) {
    return { status: 405, error: "Method not allowed" };
  }
  if (!session?.user) {
    return { status: 401, error: "Authentication required" };
  }
  if (typeof internalToken !== "string" || internalToken.trim() === "") {
    return { status: 503, error: "Engine proxy is not configured" };
  }
  const userId = resolveEngineUserId(session);
  if (!userId) {
    return { status: 401, error: "Authenticated engine user is unavailable" };
  }
  if (!isValidEnginePath(path)) {
    return { status: 400, error: "Invalid engine path" };
  }
  return { userId, internalToken };
}

export function buildEngineForwardHeaders({ internalToken, userId, contentType }) {
  const headers = {
    "X-Engine-Token": internalToken,
    "X-Engine-User-Id": String(userId),
  };
  if (contentType) {
    headers["Content-Type"] = contentType;
  }
  return headers;
}

/**
 * Only the content type is copied back to the browser. Upstream headers, which
 * may include credentials or internal identifiers, are never forwarded.
 */
export function sanitizeUpstreamResponseHeaders(upstreamHeaders) {
  const contentType =
    typeof upstreamHeaders?.get === "function"
      ? upstreamHeaders.get("content-type")
      : null;
  return { "Content-Type": contentType || "application/json" };
}
