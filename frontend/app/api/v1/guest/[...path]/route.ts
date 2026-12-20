import { isIP } from "node:net";
import type { NextRequest } from "next/server";

import { getApiBaseUrl } from "@/lib/api";

const cookieNames = ["stayos_guest_session", "stayos_csrf_token"];
const allowedRoutes: Record<string, Set<string>> = {
  GET: new Set(["me", "menu", "orders", "requests", "invoice"]),
  POST: new Set(["session/exchange", "orders", "requests", "assistant/messages", "knowledge/query", "realtime-ticket"]),
  DELETE: new Set(["session"]),
};
const unavailable = "Guest services are temporarily unavailable. Please try again shortly.";

function error(status: number, code: string, message: string): Response {
  return Response.json({ code, message }, { status, headers: { "Cache-Control": "no-store" } });
}

async function forwardGuestRequest(
  request: NextRequest,
  { params }: { params: Promise<{ path: string[] }> },
): Promise<Response> {
  const route = (await params).path.join("/");
  if (!allowedRoutes[request.method]?.has(route)) {
    return error(404, "not_found", "Guest resource not found.");
  }
  const origin = request.headers.get("origin");
  // Next.js can construct nextUrl with its internal hostname. Compare against the public request host.
  const host = request.headers.get("host");
  const protocol = process.env.VERCEL === "1" ? "https:" : request.nextUrl.protocol;
  const siteOrigin = host ? `${protocol}//${host}` : request.nextUrl.origin;
  if (request.method !== "GET" && origin !== siteOrigin) {
    return error(403, "csrf_invalid_origin", "Open the guest portal directly and try again.");
  }

  const headers = new Headers({ Accept: "application/json" });
  for (const name of ["origin", "x-csrf-token", "idempotency-key", "content-type"]) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  const cookies = cookieNames.flatMap((name) => {
    const value = request.cookies.get(name)?.value;
    return value && /^[A-Za-z0-9_-]+$/.test(value) ? [name + "=" + value] : [];
  });
  if (cookies.length) headers.set("Cookie", cookies.join("; "));

  // On Vercel this value comes from the hosting edge, rather than the browser's X-Forwarded-For.
  const clientIp = process.env.VERCEL === "1" ? request.headers.get("x-vercel-forwarded-for") : null;
  if (clientIp && isIP(clientIp)) headers.set("X-Forwarded-For", clientIp);

  const maxBodyBytes = 32_768;
  if (Number(request.headers.get("content-length")) > maxBodyBytes) {
    return error(413, "payload_too_large", "Guest request is too large.");
  }
  const body = request.body ? await request.arrayBuffer() : undefined;
  if (body && body.byteLength > maxBodyBytes) {
    return error(413, "payload_too_large", "Guest request is too large.");
  }

  let upstream: Response;
  try {
    const url = getApiBaseUrl() + "/api/v1/guest/" + route + request.nextUrl.search;
    upstream = await fetch(url, { method: request.method, headers, body, cache: "no-store", redirect: "manual" });
  } catch {
    return error(503, "guest_api_unavailable", unavailable);
  }
  if ((upstream.status >= 300 && upstream.status < 400) ||
      (upstream.status >= 500 && !upstream.headers.get("content-type")?.includes("application/json"))) {
    await upstream.body?.cancel();
    return error(502, "guest_api_unavailable", unavailable);
  }

  const responseHeaders = new Headers({ "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" });
  for (const name of ["content-type", "retry-after", "x-request-id"]) {
    const value = upstream.headers.get(name);
    if (value) responseHeaders.set(name, value);
  }
  if (upstream.ok && (route === "session/exchange" || route === "session")) {
    const upstreamCookies = upstream.headers.getSetCookie();
    if (route === "session/exchange" && !cookieNames.every((name) => upstreamCookies.some((cookie) => cookie.startsWith(name + "=")))) {
      await upstream.body?.cancel();
      return Response.json({ code: "guest_session_not_established", message: unavailable,
        request_id: upstream.headers.get("x-request-id") ?? undefined }, { status: 502, headers: responseHeaders });
    }
    for (const cookie of upstreamCookies) {
      if (!cookieNames.some((name) => cookie.startsWith(name + "="))) continue;
      let firstParty = cookie.replace(/;\s*(?:Domain|SameSite)=[^;]+/gi, "");
      if (protocol === "https:" && !/;\s*Secure(?:;|$)/i.test(firstParty)) firstParty += "; Secure";
      responseHeaders.append("Set-Cookie", firstParty + "; SameSite=Lax");
    }
    if (route === "session/exchange") {
      // Legacy API clients retain the existing contract. The web portal gets the session only as an HttpOnly cookie.
      await upstream.body?.cancel();
      return Response.json({}, { headers: responseHeaders });
    }
  }
  return new Response(upstream.body, { status: upstream.status, headers: responseHeaders });
}

export { forwardGuestRequest as DELETE, forwardGuestRequest as GET, forwardGuestRequest as POST };
