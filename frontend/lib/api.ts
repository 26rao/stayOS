export interface ApiErrorPayload {
  code: string;
  message: string;
  request_id?: string;
}

export interface MembershipSummary {
  hotel_id: string;
  hotel_name: string;
  hotel_slug: string;
  hotel_timezone?: string;
  role: string;
}

export interface MeResponse {
  user_id: string;
  email: string | null;
  memberships: MembershipSummary[];
}

export class ApiError extends Error {
  status: number;
  code: string;
  requestId?: string;

  constructor(status: number, payload: ApiErrorPayload) {
    super(payload.message);
    this.status = status;
    this.code = payload.code;
    this.requestId = payload.request_id;
  }
}

const TOKEN_STORAGE_KEY = "stayos_access_token";
const REFRESH_STORAGE_KEY = "stayos_staff_refresh";
const ACTIVE_HOTEL_STORAGE_KEY = "stayos_active_hotel_id";
export const STAFF_SESSION_EXPIRED = "stayos:staff-session-expired";

interface StaffSession {
  access_token: string;
  refresh_token?: string;
  expires_in?: number;
}

interface StaffRefresh {
  token: string;
  expiresAt: number;
}

let refreshingStaffSession: { token: string; promise: Promise<string | null> } | null = null;
let staffSessionGeneration = 0;

export function getApiBaseUrl(): string {
  return (
    process.env.NEXT_PUBLIC_API_BASE_URL?.replace(/\/$/, "") ||
    "http://localhost:8000"
  );
}

export function getStoredToken(): string | null {
  try {
    return typeof window === "undefined" ? null : window.sessionStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredStaffSession(session: StaffSession): void {
  staffSessionGeneration++;
  storeStaffTokens(session);
}

function storeStaffTokens(session: StaffSession): void {
  if (typeof window !== "undefined") {
    window.sessionStorage.setItem(TOKEN_STORAGE_KEY, session.access_token);
    if (session.refresh_token) {
      window.sessionStorage.setItem(REFRESH_STORAGE_KEY, JSON.stringify({
        token: session.refresh_token,
        expiresAt: session.expires_in ? Date.now() + session.expires_in * 1_000 : 0,
      } satisfies StaffRefresh));
    } else {
      window.sessionStorage.removeItem(REFRESH_STORAGE_KEY);
    }
  }
}

function getStoredStaffRefresh(): StaffRefresh | null {
  try {
    const value = window.sessionStorage.getItem(REFRESH_STORAGE_KEY);
    return value ? JSON.parse(value) as StaffRefresh : null;
  } catch {
    return null;
  }
}

export function clearStoredToken(): void {
  staffSessionGeneration++;
  if (typeof window !== "undefined") {
    window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
    window.sessionStorage.removeItem(REFRESH_STORAGE_KEY);
    window.sessionStorage.removeItem(ACTIVE_HOTEL_STORAGE_KEY);
  }
}

export function getStoredActiveHotelId(): string | null {
  if (typeof window === "undefined") return null;
  return window.sessionStorage.getItem(ACTIVE_HOTEL_STORAGE_KEY);
}

export function setStoredActiveHotelId(hotelId: string): void {
  if (typeof window !== "undefined") {
    window.sessionStorage.setItem(ACTIVE_HOTEL_STORAGE_KEY, hotelId);
  }
}

async function performFetch(url: string, init: RequestInit): Promise<Response> {
  try {
    return await fetch(url, init);
  } catch {
    throw new ApiError(0, {
      code: "network_error",
      message:
        "Unable to reach the StayOS server. The service may be waking up or blocked by cross-origin configuration. Please retry.",
    });
  }
}

export function getCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const target = `${name}=`;
  for (const part of document.cookie.split(";")) {
    const trimmed = part.trim();
    if (trimmed.startsWith(target)) {
      return decodeURIComponent(trimmed.slice(target.length));
    }
  }
  return null;
}

export async function guestFetch<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const headers = new Headers(init.headers);
  if (
    init.body &&
    !(init.body instanceof FormData) &&
    !headers.has("Content-Type")
  ) {
    headers.set("Content-Type", "application/json");
  }
  const method = (init.method || "GET").toUpperCase();
  if (
    ["POST", "PUT", "PATCH", "DELETE"].includes(method) &&
    !headers.has("X-CSRF-Token")
  ) {
    const csrf = getCookie("stayos_csrf_token");
    if (csrf) {
      headers.set("X-CSRF-Token", csrf);
    }
  }

  const res = await performFetch(path, {
    ...init,
    credentials: "same-origin",
    headers,
  });

  if (!res.ok) {
    const body = (await res.json().catch(() => ({
      code: "http_error",
      message: res.statusText || "Request failed",
    }))) as ApiErrorPayload;
    throw new ApiError(res.status, body);
  }

  return res.status === 204 ? (undefined as T) : (await res.json()) as T;
}

function requestSupabaseToken(grant: "password" | "refresh_token", payload: Record<string, string>) {
  const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL?.replace(/\/$/, "");
  const anonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;
  if (!supabaseUrl || !anonKey) {
    throw new Error(
      "NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_ANON_KEY must be configured.",
    );
  }

  return performFetch(`${supabaseUrl}/auth/v1/token?grant_type=${grant}`, {
    method: "POST",
    headers: {
      apikey: anonKey,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });
}

export async function signInWithSupabasePassword(email: string, password: string): Promise<StaffSession> {
  const res = await requestSupabaseToken("password", { email, password });
  const body = await res.json().catch(() => ({})) as StaffSession;
  if (!res.ok || !body.access_token) {
    // Return a generic error without exposing provider account/enumeration messages.
    if (res.status >= 500) {
      throw new Error("Unable to sign in right now. Please try again.");
    }
    throw new Error("Invalid email or password.");
  }
  return body;
}

async function renewStaffToken(previousAccess: string, generation: number): Promise<string | null> {
  if (generation !== staffSessionGeneration) return null;
  if (getStoredToken() !== previousAccess) return getStoredToken();
  const saved = getStoredStaffRefresh();
  if (!saved?.token) return null;
  if (refreshingStaffSession?.token === saved.token) return refreshingStaffSession.promise;

  const promise = (async () => {
    const res = await requestSupabaseToken("refresh_token", { refresh_token: saved.token });
    if (generation !== staffSessionGeneration) return null;
    if (getStoredStaffRefresh()?.token !== saved.token || getStoredToken() !== previousAccess) return getStoredToken();
    if ([400, 401, 403].includes(res.status)) return null;
    const session = await res.json().catch(() => ({})) as StaffSession;
    if (!res.ok || !session.access_token || !session.refresh_token) {
      throw new ApiError(res.ok ? 502 : res.status, {
        code: "staff_refresh_unavailable", message: "Unable to refresh your session right now. Please retry.",
      });
    }
    if (generation !== staffSessionGeneration) return null;
    if (getStoredStaffRefresh()?.token !== saved.token || getStoredToken() !== previousAccess) return getStoredToken();
    storeStaffTokens(session);
    return session.access_token;
  })();
  refreshingStaffSession = { token: saved.token, promise };
  try {
    return await promise;
  } finally {
    if (refreshingStaffSession?.promise === promise) refreshingStaffSession = null;
  }
}

function markStaffTokenExpired(token: string, generation: number) {
  if (generation !== staffSessionGeneration || token !== getStoredToken()) return;
  clearStoredToken();
  window.dispatchEvent(new Event(STAFF_SESSION_EXPIRED));
}

export async function apiFetch<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const headers = new Headers(init.headers);
  const staffRoute = path === "/api/v1/me" || path.startsWith("/api/v1/hotels/");
  const generation = staffSessionGeneration;
  let token = staffRoute && !headers.has("Authorization") ? getStoredToken() : null;
  if (
    init.body &&
    !(init.body instanceof FormData) &&
    !headers.has("Content-Type")
  ) {
    headers.set("Content-Type", "application/json");
  }
  let refreshed = false;
  const expiresAt = token ? getStoredStaffRefresh()?.expiresAt : 0;
  if (token && expiresAt && expiresAt <= Date.now() + 30_000) {
    const next = await renewStaffToken(token, generation);
    if (!next || generation !== staffSessionGeneration) {
      markStaffTokenExpired(token, generation);
      throw new ApiError(401, { code: "unauthenticated", message: "Your session expired. Please sign in again." });
    }
    token = next;
    refreshed = true;
  }
  if (token) headers.set("Authorization", `Bearer ${token}`);

  const send = () => performFetch(`${getApiBaseUrl()}${path}`, { ...init, headers });
  let res = await send();
  // These endpoints verify the bearer before any handler, including uploads, can mutate data.
  if (res.status === 401 && token && !refreshed && !init.signal?.aborted) {
    const next = await renewStaffToken(token, generation);
    if (next && generation === staffSessionGeneration) {
      void res.body?.cancel().catch(() => undefined);
      token = next;
      headers.set("Authorization", `Bearer ${token}`);
      res = await send();
    }
  }

  if (!res.ok) {
    if (res.status === 401 && token) markStaffTokenExpired(token, generation);
    const body = (await res.json().catch(() => ({
      code: "http_error",
      message: res.statusText || "Request failed",
    }))) as ApiErrorPayload;
    throw new ApiError(res.status, body);
  }

  return (await res.json()) as T;
}

export async function fetchMe(candidateToken?: string): Promise<MeResponse> {
  return apiFetch<MeResponse>("/api/v1/me", candidateToken ? {
    headers: { Authorization: `Bearer ${candidateToken}` },
  } : undefined);
}
