"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { FormEvent, Suspense, useEffect, useState } from "react";

import { apiFetch, guestFetch, setCsrfToken, setGuestToken } from "@/lib/api";

interface RoomAccessInfo {
  hotel_name: string;
  hotel_slug: string;
  room_number: string;
}

interface ExchangeResult {
  session_token: string;
  csrf_token?: string | null;
}

function GuestAccessForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const hotelSlug = searchParams.get("hotel") ?? "";
  const roomNumber = searchParams.get("room") ?? "";

  const [roomInfo, setRoomInfo] = useState<RoomAccessInfo | null>(null);
  const [credential, setCredential] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!hotelSlug || !roomNumber) return;
    let cancelled = false;
    apiFetch<RoomAccessInfo>(
      `/api/v1/public/${encodeURIComponent(hotelSlug)}/rooms/${encodeURIComponent(roomNumber)}/access-info`,
    )
      .then((info) => {
        if (!cancelled) setRoomInfo(info);
      })
      .catch(() => {
        if (!cancelled) setRoomInfo(null);
      });
    return () => {
      cancelled = true;
    };
  }, [hotelSlug, roomNumber]);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await guestFetch<ExchangeResult>(
        "/api/v1/guest/session/exchange",
        {
          method: "POST",
          body: JSON.stringify({
            credential: credential.trim(),
            hotel_slug: hotelSlug || null,
            room_number: roomNumber || null,
          }),
        },
      );
      setGuestToken(res.session_token);
      if (res.csrf_token) {
        setCsrfToken(res.csrf_token);
      }
      router.push("/guest");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Invalid or expired guest key",
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center px-6 py-12">
      <Link
        href="/"
        className="text-sm font-medium text-slate-600 hover:text-slate-900"
      >
        ← StayOS Home
      </Link>
      <h1 className="mt-4 text-2xl font-semibold tracking-tight">
        Guest Room Access
      </h1>
      <p className="mt-1 text-sm text-slate-600">
        {roomInfo
          ? `${roomInfo.hotel_name} · Room ${roomInfo.room_number}`
          : "Enter the check-in access credential issued by reception."}
      </p>

      <form
        onSubmit={handleSubmit}
        className="mt-6 space-y-4 rounded-lg border border-slate-200 bg-white p-6 shadow-sm"
      >
        <div>
          <label
            htmlFor="guest-credential"
            className="block text-sm font-medium text-slate-700"
          >
            Stay credential
          </label>
          <input
            id="guest-credential"
            type="password"
            required
            value={credential}
            onChange={(e) => setCredential(e.target.value)}
            placeholder="Paste credential from reception"
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-slate-900 focus:outline-none"
          />
        </div>

        {error && (
          <p
            role="alert"
            className="rounded-md bg-red-50 px-3 py-2 text-sm text-red-700"
          >
            {error}
          </p>
        )}

        <button
          type="submit"
          disabled={loading}
          className="w-full rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
        >
          {loading ? "Verifying..." : "Unlock guest portal"}
        </button>
      </form>
    </main>
  );
}

export default function GuestAccessPage() {
  return (
    <Suspense
      fallback={
        <main className="mx-auto max-w-md px-6 py-12 text-sm text-slate-500">
          Loading guest access...
        </main>
      }
    >
      <GuestAccessForm />
    </Suspense>
  );
}
