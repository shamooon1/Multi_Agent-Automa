import { getServerSession } from "next-auth";

import { authOptions } from "@/app/api/auth/[...nextauth]/route";
import { API_BASE_URL } from "@/lib/api";
import {
  buildEngineForwardHeaders,
  evaluateEngineProxyRequest,
  isForwardedMethod,
  sanitizeUpstreamResponseHeaders,
} from "@/lib/engineProxy.mjs";

export const dynamic = "force-dynamic";

function jsonError(message, status) {
  return Response.json({ error: message }, { status });
}

async function proxyEngineRequest(request, context) {
  const session = await getServerSession(authOptions);
  const { path = [] } = await context.params;

  const decision = evaluateEngineProxyRequest({
    method: request.method,
    session,
    internalToken: process.env.ENGINE_INTERNAL_TOKEN,
    path,
  });
  if (decision.error) {
    return jsonError(decision.error, decision.status);
  }

  // Next.js strips trailing slashes from incoming URLs (308 redirect), but
  // every Django engine route ends with "/". With APPEND_SLASH, Django cannot
  // redirect a POST and raises a RuntimeError (HTML 500), so always restore it.
  const target = new URL(
    `${API_BASE_URL}/api/engine/${path.map(encodeURIComponent).join("/")}/`,
  );
  target.search = request.nextUrl.search;

  const init = {
    method: request.method,
    headers: buildEngineForwardHeaders({
      internalToken: decision.internalToken,
      userId: decision.userId,
    }),
    cache: "no-store",
  };

  if (request.method !== "GET") {
    const body = await request.text();
    if (body) {
      init.body = body;
      init.headers = buildEngineForwardHeaders({
        internalToken: decision.internalToken,
        userId: decision.userId,
        contentType:
          request.headers.get("content-type") || "application/json",
      });
    }
  }

  try {
    const response = await fetch(target, init);
    const body = await response.text();
    const upstreamType = response.headers.get("content-type") || "";
    if (!response.ok && !upstreamType.includes("application/json")) {
      // Django's HTML debug page is useless to the dashboard; surface a
      // readable JSON error instead and keep the details in the server log.
      const title = body.match(/<title>([\s\S]*?)<\/title>/i)?.[1]?.trim();
      console.error(
        `Engine API ${request.method} ${target.pathname} -> ${response.status}${title ? `: ${title}` : ""}`,
      );
      return jsonError(
        `Engine backend error (${response.status})${title ? `: ${title.replace(/\s+/g, " ")}` : ""}. Check the Django terminal for details.`,
        response.status,
      );
    }
    return new Response(body, {
      status: response.status,
      headers: sanitizeUpstreamResponseHeaders(response.headers),
    });
  } catch {
    return jsonError("Engine API is unavailable", 502);
  }
}

async function handle(request, context) {
  if (!isForwardedMethod(request.method)) {
    return jsonError("Method not allowed", 405);
  }
  return proxyEngineRequest(request, context);
}

export async function GET(request, context) {
  return handle(request, context);
}

export async function POST(request, context) {
  return handle(request, context);
}

export async function PATCH(request, context) {
  return handle(request, context);
}
