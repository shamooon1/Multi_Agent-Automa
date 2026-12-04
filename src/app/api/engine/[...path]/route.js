import { getServerSession } from "next-auth";

import { authOptions } from "@/app/api/auth/[...nextauth]/route";
import { API_BASE_URL } from "@/lib/api";

export const dynamic = "force-dynamic";

const FORWARDED_METHODS = new Set(["GET", "POST", "PATCH"]);

function jsonError(message, status) {
  return Response.json({ error: message }, { status });
}

async function proxyEngineRequest(request, context) {
  const session = await getServerSession(authOptions);
  if (!session?.user) {
    return jsonError("Authentication required", 401);
  }

  const internalToken = process.env.ENGINE_INTERNAL_TOKEN;
  if (!internalToken) {
    return jsonError("Engine proxy is not configured", 503);
  }

  const userId = session.user.id ?? session.user.email;
  if (userId === undefined || userId === null || String(userId).trim() === "") {
    return jsonError("Authenticated engine user is unavailable", 401);
  }

  const { path = [] } = await context.params;
  if (
    !Array.isArray(path) ||
    path.length === 0 ||
    path.some((segment) => !segment || segment === "." || segment === "..")
  ) {
    return jsonError("Invalid engine path", 400);
  }

  const target = new URL(
    `${API_BASE_URL}/api/engine/${path.map(encodeURIComponent).join("/")}`,
  );
  target.search = request.nextUrl.search;

  const init = {
    method: request.method,
    headers: {
      "X-Engine-Token": internalToken,
      "X-Engine-User-Id": String(userId),
    },
    cache: "no-store",
  };

  if (request.method !== "GET") {
    const body = await request.text();
    if (body) {
      init.body = body;
      init.headers["Content-Type"] =
        request.headers.get("content-type") || "application/json";
    }
  }

  try {
    const response = await fetch(target, init);
    const body = await response.text();
    return new Response(body, {
      status: response.status,
      headers: {
        "Content-Type":
          response.headers.get("content-type") || "application/json",
      },
    });
  } catch {
    return jsonError("Engine API is unavailable", 502);
  }
}

async function handle(request, context) {
  if (!FORWARDED_METHODS.has(request.method)) {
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
