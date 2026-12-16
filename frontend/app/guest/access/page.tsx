"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { FormEvent, Suspense, useEffect, useState } from "react";

import { IconBed, IconShield } from "@/components/ui/icons";
import { Badge, Button, Card, ErrorBanner } from "@/components/ui/primitives";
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
    <main className="flex min-h-screen flex-col justify-center bg-ivory px-5 py-12 text-ink">
      <div className="mx-auto w-full max-w-md">
        <div className="mb-6 flex items-center justify-between">
          <Link href="/" className="flex items-center gap-2">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-forest text-sm font-semibold text-white">
              S
            </span>
            <span className="text-sm font-semibold text-ink">StayOS</span>
          </Link>
          <Link href="/" className="text-xs font-medium text-ink-muted hover:text-ink">
            ← Home
          </Link>
        </div>

        <Card className="overflow-hidden">
          <div className="bg-forest px-6 py-6 text-white">
            <Badge variant="gold">QR Room Key Access</Badge>
            <h1 className="mt-3 text-xl font-semibold tracking-tight">
              {roomInfo ? roomInfo.hotel_name : "Guest Room Access"}
            </h1>
            <p className="mt-1 flex items-center gap-2 text-sm text-white/80">
              <IconBed className="h-4 w-4 text-gold" />
              {roomInfo
                ? `Room ${roomInfo.room_number} · Private Stay Portal`
                : "Enter the check-in stay credential issued by reception."}
            </p>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4 p-6">
            <div>
              <label
                htmlFor="guest-credential"
                className="block text-sm font-medium text-ink"
              >
                Stay credential
              </label>
              <input
                id="guest-credential"
                type="password"
                required
                value={credential}
                onChange={(e) => setCredential(e.target.value)}
                placeholder="Enter your stay access code"
                className="mt-1.5 h-11 w-full rounded-lg border border-border-warm bg-surface px-3 text-sm focus:border-forest focus:outline-none"
              />
            </div>

            {error && <ErrorBanner message={error} />}

            <Button type="submit" disabled={loading} className="h-11 w-full">
              {loading ? "Verifying key..." : "Unlock guest portal"}
            </Button>

            <p className="flex items-center justify-center gap-1.5 text-[11px] text-ink-muted">
              <IconShield className="h-3.5 w-3.5 text-forest" />
              Scoped strictly to your active stay and room
            </p>
          </form>
        </Card>
      </div>
    </main>
  );
}

export default function GuestAccessPage() {
  return (
    <Suspense
      fallback={
        <main className="mx-auto flex min-h-screen max-w-md items-center justify-center px-6 py-12 text-sm text-ink-muted">
          Loading guest access...
        </main>
      }
    >
      <GuestAccessForm />
    </Suspense>
  );
}
