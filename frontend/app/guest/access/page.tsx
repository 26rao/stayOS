"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { FormEvent, Suspense, useEffect, useRef, useState } from "react";

import { IconBed, IconShield } from "@/components/ui/icons";
import { Badge, Button, Card, ErrorBanner } from "@/components/ui/primitives";
import { ApiError, apiFetch, guestFetch } from "@/lib/api";
import { hotelDisplayName } from "@/lib/hotelDisplayName";

const BOOKING_REFERENCE = /^(?:STY-(?:[0-9a-f]{8}|[0-9a-f]{16})|STG-[0-9a-f]{16}|BANYANP-\d{8}-\d{3})$/i;

interface RoomAccessInfo {
  hotel_name: string;
  hotel_slug: string;
  room_number: string;
}

function GuestAccessForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const hotelSlug = searchParams.get("hotel") ?? "";
  const roomNumber = searchParams.get("room") ?? "";

  const [roomInfo, setRoomInfo] = useState<RoomAccessInfo | null>(null);
  const [credential, setCredential] = useState("");
  const [showCode, setShowCode] = useState(false);
  const [canContinue, setCanContinue] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [failureId, setFailureId] = useState<string>();
  const submitting = useRef(false);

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

  async function hasSessionForRoom() {
    const session = await guestFetch<{ hotel_slug: string; room_number: string }>("/api/v1/guest/me");
    return (!hotelSlug || session.hotel_slug === hotelSlug) && (!roomNumber || session.room_number === roomNumber);
  }

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const enteredCode = credential.trim();
    if (submitting.current || !enteredCode) return;
    setError(null);
    setFailureId(undefined);
    setCanContinue(false);
    if (BOOKING_REFERENCE.test(enteredCode)) {
      setError("This is your booking reference, not your guest access code. Please obtain a one-time stay access code from reception after check-in.");
      return;
    }
    submitting.current = true;
    setLoading(true);
    let exchangeAccepted = false;
    try {
      await guestFetch(
        "/api/v1/guest/session/exchange",
        {
          method: "POST",
          body: JSON.stringify({
            credential: enteredCode,
            hotel_slug: hotelSlug || null,
            room_number: roomNumber || null,
          }),
        },
      );
      exchangeAccepted = true;
      if (!(await hasSessionForRoom())) {
        throw new ApiError(401, { code: "guest_session_mismatch", message: "This session belongs to another room." });
      }
      setCredential("");
      router.replace("/guest");
    } catch (err) {
      if (err instanceof ApiError) setFailureId(err.requestId);
      const existing = await hasSessionForRoom().catch(() => false);
      setCanContinue(existing);
      if (existing) {
        setError(null);
      } else if (exchangeAccepted) {
        setError("The code was accepted, but this browser couldn't open the session. Open StayOS in your browser with cookies enabled, then ask reception for a fresh code.");
      } else if (err instanceof ApiError && err.status === 401) {
        setError("This code could not unlock your stay. Copy the latest access code exactly, or ask reception to issue a fresh one for your room.");
      } else if (err instanceof ApiError && err.status === 429) {
        setError("There have been too many attempts. Wait a minute before trying again, or ask reception for help.");
      } else {
        setError("We couldn't verify access to your stay. Try again when the connection is back. If the code is then rejected, ask reception for a fresh one.");
      }
      submitting.current = false;
      setLoading(false);
    }
  }

  return (
    <main className="flex min-h-screen w-full min-w-0 flex-col justify-center bg-ivory px-4 py-8 text-ink sm:px-5 sm:py-12">
      <div className="mx-auto w-full min-w-0 max-w-md">
        <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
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

        <Card className="min-w-0 overflow-hidden">
          <div className="bg-forest px-5 py-6 text-white sm:px-6">
            <Badge variant="gold">QR Room Key Access</Badge>
            <h1 className="mt-3 text-xl font-semibold tracking-tight">
              {roomInfo ? hotelDisplayName(roomInfo.hotel_name) : "Guest Room Access"}
            </h1>
            <p className="mt-1 flex items-start gap-2 text-sm text-white/80">
              <IconBed className="mt-0.5 h-4 w-4 shrink-0 text-gold" />
              <span className="min-w-0 break-words">{roomInfo
                ? `Room ${roomInfo.room_number} · Private Stay Portal`
                : "Use the one-time access code issued at check-in."}</span>
            </p>
          </div>

          <form onSubmit={handleSubmit} aria-busy={loading} className="min-w-0 space-y-4 p-5 sm:p-6">
            <div>
              <label
                htmlFor="guest-credential"
                className="block text-sm font-medium text-ink"
              >
                Stay access code
              </label>
              <p id="guest-code-help" className="mt-1 text-xs text-ink-muted">Paste the latest code from reception. The booking reference and the room QR link are separate.</p>
              <div className="mt-2 flex min-w-0 gap-2">
                <input
                  id="guest-credential"
                  type={showCode ? "text" : "password"}
                  required
                  disabled={loading}
                  value={credential}
                  onChange={(e) => setCredential(e.target.value)}
                  aria-describedby="guest-code-help"
                  autoCapitalize="none"
                  autoComplete="one-time-code"
                  spellCheck={false}
                  maxLength={256}
                  className="h-11 min-w-0 flex-1 rounded-lg border border-border-warm bg-surface px-3 text-base focus:border-forest focus:outline-none"
                />
                <Button type="button" variant="secondary" aria-controls="guest-credential" onClick={() => setShowCode(!showCode)}>
                  {showCode ? "Hide code" : "Show code"}
                </Button>
              </div>
            </div>

            {error && <ErrorBanner message={error} />}
            {error && failureId && <p className="break-all text-xs text-ink-muted">Support reference: {failureId}</p>}

            {canContinue ? (
              <Button type="button" className="h-11 w-full" onClick={() => router.replace("/guest")}>
                Continue to your stay
              </Button>
            ) : (
              <Button type="submit" disabled={loading || !credential.trim()} className="h-11 w-full">
                {loading ? "Checking access…" : "Unlock guest portal"}
              </Button>
            )}

            <p className="flex items-center justify-center gap-1.5 text-center text-xs text-ink-muted">
              <IconShield className="h-3.5 w-3.5 shrink-0 text-forest" />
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
