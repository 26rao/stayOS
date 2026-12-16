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
const ACTIVE_HOTEL_STORAGE_KEY = "stayos_active_hotel_id";
const GUEST_TOKEN_STORAGE_KEY = "stayos_guest_token";
const GUEST_CSRF_STORAGE_KEY = "stayos_csrf_token";
export const STAFF_SESSION_EXPIRED = "stayos:staff-session-expired";

export function getApiBaseUrl(): string {
  return (
    process.env.NEXT_PUBLIC_API_BASE_URL?.replace(/\/$/, "") ||
    "http://localhost:8000"
  );
}

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.sessionStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredToken(token: string): void {
  if (typeof window !== "undefined") {
    window.sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
  }
}

export function clearStoredToken(): void {
  if (typeof window !== "undefined") {
    window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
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

export function getGuestToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.sessionStorage.getItem(GUEST_TOKEN_STORAGE_KEY);
}

export function setGuestToken(token: string): void {
  if (typeof window !== "undefined") {
    window.sessionStorage.setItem(GUEST_TOKEN_STORAGE_KEY, token);
  }
}

export function clearGuestToken(): void {
  if (typeof window !== "undefined") {
    window.sessionStorage.removeItem(GUEST_TOKEN_STORAGE_KEY);
    window.sessionStorage.removeItem(GUEST_CSRF_STORAGE_KEY);
  }
}

export function getCsrfToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.sessionStorage.getItem(GUEST_CSRF_STORAGE_KEY);
}

export function setCsrfToken(token: string): void {
  if (typeof window !== "undefined") {
    window.sessionStorage.setItem(GUEST_CSRF_STORAGE_KEY, token);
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
  const token = getGuestToken();
  const headers = new Headers(init.headers);
  if (
    init.body &&
    !(init.body instanceof FormData) &&
    !headers.has("Content-Type")
  ) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const method = (init.method || "GET").toUpperCase();
  if (
    ["POST", "PUT", "PATCH", "DELETE"].includes(method) &&
    !headers.has("X-CSRF-Token")
  ) {
    const csrf = getCookie("stayos_csrf_token") || getCsrfToken();
    if (csrf) {
      headers.set("X-CSRF-Token", csrf);
    }
  }

  const res = await performFetch(`${getApiBaseUrl()}${path}`, {
    ...init,
    credentials: "include",
    headers,
  });

  if (!res.ok) {
    const body = (await res.json().catch(() => ({
      code: "http_error",
      message: res.statusText || "Request failed",
    }))) as ApiErrorPayload;
    throw new ApiError(res.status, body);
  }

  return (await res.json()) as T;
}

export async function signInWithSupabasePassword(
  email: string,
  password: string,
): Promise<string> {
  const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL?.replace(/\/$/, "");
  const anonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;
  if (!supabaseUrl || !anonKey) {
    throw new Error(
      "NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_ANON_KEY must be configured.",
    );
  }

  const res = await performFetch(`${supabaseUrl}/auth/v1/token?grant_type=password`, {
    method: "POST",
    headers: {
      apikey: anonKey,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ email, password }),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok || !body.access_token) {
    // Return a generic error without exposing provider account/enumeration messages.
    if (res.status >= 500) {
      throw new Error("Unable to sign in right now. Please try again.");
    }
    throw new Error("Invalid email or password.");
  }
  return body.access_token as string;
}

export async function apiFetch<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const headers = new Headers(init.headers);
  const token = headers.has("Authorization") ? null : getStoredToken();
  if (
    init.body &&
    !(init.body instanceof FormData) &&
    !headers.has("Content-Type")
  ) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const res = await performFetch(`${getApiBaseUrl()}${path}`, {
    ...init,
    headers,
  });

  if (!res.ok) {
    if (
      res.status === 401 && token && token === getStoredToken() &&
      (path === "/api/v1/me" || path.startsWith("/api/v1/hotels/"))
    ) {
      clearStoredToken();
      window.dispatchEvent(new Event(STAFF_SESSION_EXPIRED));
    }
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
