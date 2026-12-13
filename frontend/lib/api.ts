export interface ApiErrorPayload {
  code: string;
  message: string;
  request_id?: string;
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
const GUEST_TOKEN_STORAGE_KEY = "stayos_guest_token";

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
  }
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

  const res = await fetch(`${getApiBaseUrl()}${path}`, {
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

  const res = await fetch(`${supabaseUrl}/auth/v1/token?grant_type=password`, {
    method: "POST",
    headers: {
      apikey: anonKey,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({ email, password }),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok || !body.access_token) {
    throw new Error(
      body.error_description || body.msg || "Invalid email or password",
    );
  }
  setStoredToken(body.access_token);
  return body.access_token as string;
}

export async function apiFetch<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const token = getStoredToken();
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

  const res = await fetch(`${getApiBaseUrl()}${path}`, {
    ...init,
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
