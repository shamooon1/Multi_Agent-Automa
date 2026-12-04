/**
 * Shared API configuration.
 *
 * Set NEXT_PUBLIC_API_URL to point the dashboard at a deployed backend.
 * Defaults to the local Django development server.
 */
export const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000"
).replace(/\/+$/, "");

export function apiUrl(path) {
  return `${API_BASE_URL}${path.startsWith("/") ? path : `/${path}`}`;
}

/**
 * Same-origin engine endpoint. The Next.js proxy injects the internal engine
 * token and the authenticated user identity server-side.
 */
export function engineUrl(path) {
  const clean = path.replace(/^\/+/, "");
  return `/api/engine/${clean}`;
}

export async function engineRequest(path, { method = "GET", body, signal } = {}) {
  const response = await fetch(engineUrl(path), {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
    cache: "no-store",
  });

  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const message =
      data?.error || data?.detail || `Engine request failed (${response.status})`;
    throw new Error(message);
  }
  return data;
}
