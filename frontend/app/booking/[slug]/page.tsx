"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { FormEvent, useCallback, useEffect, useState } from "react";

import {
  IconBed,
  IconCalendar,
  IconShield,
  IconSparkles,
  IconUser,
} from "@/components/ui/icons";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  Skeleton,
} from "@/components/ui/primitives";
import { apiFetch } from "@/lib/api";

interface AvailableRoom {
  room_id: string;
  room_number: string;
  room_type_id: string;
  room_type_name: string;
  capacity: number;
  nightly_rate_paise: number;
  nights: number;
  estimated_total_paise: number;
}

interface AvailabilityResponse {
  hotel_name: string;
  hotel_slug: string;
  currency: string;
  arrival_date: string;
  departure_date: string;
  guests: number;
  nights: number;
  available_rooms: AvailableRoom[];
}

interface BookingConfirmation {
  id: string;
  booking_reference: string;
  hotel_name: string;
  room_number: string;
  room_type_name: string;
  arrival_date: string;
  departure_date: string;
  guests_count: number;
  nightly_rate_snapshot: number;
  nights: number;
  estimated_total_paise: number;
  status: string;
}

interface BookingAssistantPending {
  action_id: string;
  tool: string;
  summary: string;
}

interface BookingAssistantResponse {
  conversation_id: string;
  status: string;
  reply: string;
  pending_actions: BookingAssistantPending[];
}

interface AssistantChatTurn {
  role: "user" | "assistant";
  text: string;
  pendingActions?: BookingAssistantPending[];
}

function todayOffset(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return d.toISOString().slice(0, 10);
}

function inferAmenities(roomTypeName: string, capacity: number): string[] {
  const lower = roomTypeName.toLowerCase();
  if (lower.includes("suite") || lower.includes("deluxe")) {
    return [
      `Up to ${capacity} guests`,
      "Courtyard balcony",
      "King bedding",
      "High-speed Wi-Fi",
    ];
  }
  return [
    `Up to ${capacity} guests`,
    "Queen bedding",
    "Work desk",
    "High-speed Wi-Fi",
  ];
}

export default function PublicBookingPage() {
  const params = useParams<{ slug: string }>();
  const slug = params?.slug ?? "";

  const [arrival, setArrival] = useState(() => todayOffset(1));
  const [departure, setDeparture] = useState(() => todayOffset(3));
  const [guests, setGuests] = useState(2);

  const [availability, setAvailability] = useState<AvailabilityResponse | null>(
    null,
  );
  const [selectedRoomId, setSelectedRoomId] = useState("");
  const [guestName, setGuestName] = useState("");
  const [guestEmail, setGuestEmail] = useState("");
  const [guestPhone, setGuestPhone] = useState("");

  const [searching, setSearching] = useState(false);
  const [booking, setBooking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmation, setConfirmation] = useState<BookingConfirmation | null>(
    null,
  );

  const [chatMsg, setChatMsg] = useState("");
  const [chatConvId, setChatConvId] = useState<string | null>(null);
  const [chatBusy, setChatBusy] = useState(false);
  const [chatTurns, setChatTurns] = useState<AssistantChatTurn[]>([]);

  const runSearch = useCallback(
    async (aDate: string, dDate: string, guestCount: number) => {
      if (!slug) return;
      setError(null);
      setConfirmation(null);
      setSearching(true);
      try {
        const qs = new URLSearchParams({
          arrival: aDate,
          departure: dDate,
          guests: String(guestCount),
        });
        const res = await apiFetch<AvailabilityResponse>(
          `/api/v1/public/${encodeURIComponent(slug)}/availability?${qs.toString()}`,
        );
        setAvailability(res);
        setSelectedRoomId(res.available_rooms[0]?.room_id ?? "");
      } catch (err) {
        setError(
          err instanceof Error ? err.message : "Could not check availability",
        );
        setAvailability(null);
      } finally {
        setSearching(false);
      }
    },
    [slug],
  );

  useEffect(() => {
    void runSearch(arrival, departure, guests);
    // Intentionally run once on initial slug load with default dates.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [slug]);

  async function handleSearch(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    await runSearch(arrival, departure, guests);
  }

  async function handleReserve(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!selectedRoomId) return;
    setError(null);
    setBooking(true);
    try {
      const idempotencyKey =
        typeof crypto !== "undefined" && "randomUUID" in crypto
          ? crypto.randomUUID()
          : `${Date.now()}-${Math.random()}`;
      const res = await apiFetch<BookingConfirmation>(
        `/api/v1/public/${encodeURIComponent(slug)}/reservations`,
        {
          method: "POST",
          headers: { "Idempotency-Key": idempotencyKey },
          body: JSON.stringify({
            room_id: selectedRoomId,
            arrival_date: arrival,
            departure_date: departure,
            guests,
            guest_name: guestName.trim(),
            guest_email: guestEmail.trim() || null,
            guest_phone: guestPhone.trim() || null,
          }),
        },
      );
      setConfirmation(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Booking failed");
    } finally {
      setBooking(false);
    }
  }

  async function sendAssistantMessage(text: string, confirmActionId?: string) {
    if (!text.trim() || !slug) return;
    setError(null);
    setChatBusy(true);
    if (!confirmActionId) {
      setChatTurns((prev) => [...prev, { role: "user", text: text.trim() }]);
      setChatMsg("");
    }
    try {
      const res = await apiFetch<BookingAssistantResponse>(
        `/api/v1/public/${encodeURIComponent(slug)}/assistant/messages`,
        {
          method: "POST",
          body: JSON.stringify({
            message: text.trim(),
            conversation_id: chatConvId,
            ...(confirmActionId ? { confirm_action_id: confirmActionId } : {}),
          }),
        },
      );
      setChatConvId(res.conversation_id);
      setChatTurns((prev) => [
        ...prev,
        {
          role: "assistant",
          text: res.reply,
          pendingActions: res.pending_actions,
        },
      ]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Assistant request failed");
    } finally {
      setChatBusy(false);
    }
  }

  const selectedRoom =
    availability?.available_rooms.find((r) => r.room_id === selectedRoomId) ??
    null;

  return (
    <div className="min-h-screen bg-ivory text-ink">
      <header className="border-b border-border-warm bg-surface">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-5 py-3.5 sm:px-8">
          <Link href="/" className="flex items-center gap-2.5">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-forest text-sm font-semibold text-white">
              S
            </span>
            <span className="text-sm font-semibold text-ink">StayOS</span>
          </Link>
          <div className="flex items-center gap-3 text-xs font-medium">
            <Link href="/guest/access" className="text-ink-muted hover:text-ink">
              Checked-in Guest Portal
            </Link>
            <Link href="/login" className="text-ink-muted hover:text-ink">
              Staff Sign In
            </Link>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-8 px-5 py-8 sm:px-8">
        {/* Property Hero Banner */}
        <section className="rounded-2xl bg-forest px-6 py-8 text-white shadow-xs sm:px-10 sm:py-10">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="max-w-2xl">
              <Badge variant="gold">Direct Property Booking</Badge>
              <h1 className="mt-3 text-2xl font-semibold tracking-tight sm:text-4xl">
                {availability?.hotel_name || "Reserve Your Stay"}
              </h1>
              <p className="mt-2 text-sm leading-relaxed text-white/80 sm:text-base">
                Browse live room availability, transparent nightly rates, and
                immediate reservation confirmation—no guest account required.
              </p>
            </div>
            <div className="rounded-xl border border-white/15 bg-white/10 px-4 py-3 text-xs text-white/85">
              <p className="font-semibold text-gold">Instant Confirmation</p>
              <p className="mt-0.5">Atomic overlap-safe room lock</p>
            </div>
          </div>

          {/* Search Bar */}
          <form
            onSubmit={handleSearch}
            className="mt-6 grid gap-3 rounded-xl bg-surface p-4 text-ink shadow-md sm:grid-cols-4 sm:items-end"
          >
            <div>
              <label
                htmlFor="arrival"
                className="flex items-center gap-1.5 text-xs font-medium text-ink-muted"
              >
                <IconCalendar className="h-3.5 w-3.5 text-forest" />
                Check-in
              </label>
              <input
                id="arrival"
                type="date"
                required
                value={arrival}
                onChange={(e) => setArrival(e.target.value)}
                className="mt-1.5 h-10 w-full rounded-lg border border-border-warm bg-surface px-3 text-sm text-ink"
              />
            </div>
            <div>
              <label
                htmlFor="departure"
                className="flex items-center gap-1.5 text-xs font-medium text-ink-muted"
              >
                <IconCalendar className="h-3.5 w-3.5 text-forest" />
                Check-out
              </label>
              <input
                id="departure"
                type="date"
                required
                value={departure}
                onChange={(e) => setDeparture(e.target.value)}
                className="mt-1.5 h-10 w-full rounded-lg border border-border-warm bg-surface px-3 text-sm text-ink"
              />
            </div>
            <div>
              <label
                htmlFor="guests"
                className="flex items-center gap-1.5 text-xs font-medium text-ink-muted"
              >
                <IconUser className="h-3.5 w-3.5 text-forest" />
                Guests
              </label>
              <input
                id="guests"
                type="number"
                min={1}
                max={20}
                required
                value={guests}
                onChange={(e) => setGuests(Number(e.target.value))}
                className="mt-1.5 h-10 w-full rounded-lg border border-border-warm bg-surface px-3 text-sm text-ink"
              />
            </div>
            <Button type="submit" disabled={searching} className="w-full">
              {searching ? "Checking rooms..." : "Search rooms"}
            </Button>
          </form>
        </section>

        {error && (
          <ErrorBanner
            message={error}
            onRetry={() => void runSearch(arrival, departure, guests)}
          />
        )}

        {confirmation && (
          <Card className="border-emerald-200 bg-emerald-50/70 p-6 sm:p-8">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <Badge variant="success">Confirmed</Badge>
                <h2 className="mt-2 text-2xl font-semibold text-emerald-950">
                  Reservation Confirmed
                </h2>
                <p className="mt-1 text-sm text-emerald-900">
                  Your room at {confirmation.hotel_name} is reserved. Present
                  this reference at reception upon arrival.
                </p>
              </div>
              <div className="rounded-xl border border-emerald-300 bg-white px-4 py-3 text-right">
                <p className="text-[11px] font-medium uppercase tracking-wider text-ink-muted">
                  Booking Reference
                </p>
                <p className="mt-0.5 font-mono text-lg font-semibold text-forest">
                  {confirmation.booking_reference}
                </p>
              </div>
            </div>

            <dl className="mt-6 grid gap-4 border-t border-emerald-200 pt-5 text-sm text-emerald-950 sm:grid-cols-4">
              <div>
                <dt className="text-xs text-emerald-800">Room</dt>
                <dd className="mt-0.5 font-semibold">
                  Room {confirmation.room_number} · {confirmation.room_type_name}
                </dd>
              </div>
              <div>
                <dt className="text-xs text-emerald-800">Dates</dt>
                <dd className="mt-0.5 font-semibold">
                  {confirmation.arrival_date} → {confirmation.departure_date} (
                  {confirmation.nights} nights)
                </dd>
              </div>
              <div>
                <dt className="text-xs text-emerald-800">Locked Nightly Rate</dt>
                <dd className="mt-0.5 font-semibold">
                  ₹{(confirmation.nightly_rate_snapshot / 100).toFixed(0)}/night
                </dd>
              </div>
              <div>
                <dt className="text-xs text-emerald-800">Estimated Total</dt>
                <dd className="mt-0.5 font-semibold">
                  ₹{(confirmation.estimated_total_paise / 100).toFixed(0)}
                </dd>
              </div>
            </dl>
          </Card>
        )}

        {searching && !availability && (
          <div className="grid gap-6 lg:grid-cols-12">
            <div className="space-y-3 lg:col-span-7">
              <Skeleton className="h-28 w-full" />
              <Skeleton className="h-28 w-full" />
            </div>
            <div className="lg:col-span-5">
              <Skeleton className="h-64 w-full" />
            </div>
          </div>
        )}

        {availability && !confirmation && (
          <section className="grid gap-6 lg:grid-cols-12">
            <div className="space-y-4 lg:col-span-7">
              <div className="flex items-center justify-between">
                <h2 className="text-lg font-semibold text-ink">
                  Available Rooms ({availability.nights} nights)
                </h2>
                <span className="text-xs text-ink-muted">
                  {availability.available_rooms.length} room(s) available
                </span>
              </div>

              {availability.available_rooms.length === 0 ? (
                <EmptyState
                  icon={<IconBed className="h-5 w-5" />}
                  title="No rooms match your selected dates"
                  description={`No rooms accommodate ${availability.guests} guest(s) from ${availability.arrival_date} to ${availability.departure_date}. Try adjusting dates or guest count.`}
                />
              ) : (
                <div className="space-y-3">
                  {availability.available_rooms.map((room) => {
                    const selected = selectedRoomId === room.room_id;
                    const amenities = inferAmenities(
                      room.room_type_name,
                      room.capacity,
                    );
                    return (
                      <label
                        key={room.room_id}
                        className={`block cursor-pointer rounded-xl border p-5 transition-all ${
                          selected
                            ? "border-forest bg-surface ring-2 ring-forest/15"
                            : "border-border-warm bg-surface hover:border-forest/40"
                        }`}
                      >
                        <div className="flex flex-wrap items-start justify-between gap-4">
                          <div className="flex items-start gap-3">
                            <input
                              type="radio"
                              name="room_id"
                              value={room.room_id}
                              checked={selected}
                              onChange={() => setSelectedRoomId(room.room_id)}
                              className="mt-1 accent-forest"
                            />
                            <div>
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="text-base font-semibold text-ink">
                                  Room {room.room_number}
                                </span>
                                <Badge variant={selected ? "forest" : "neutral"}>
                                  {room.room_type_name}
                                </Badge>
                              </div>
                              <div className="mt-2.5 flex flex-wrap gap-2">
                                {amenities.map((a) => (
                                  <span
                                    key={a}
                                    className="rounded-md bg-ivory px-2 py-0.5 text-xs text-ink-muted"
                                  >
                                    {a}
                                  </span>
                                ))}
                              </div>
                            </div>
                          </div>
                          <div className="text-right">
                            <p className="text-lg font-semibold text-ink">
                              ₹{(room.estimated_total_paise / 100).toFixed(0)}
                            </p>
                            <p className="text-xs text-ink-muted">
                              ₹{(room.nightly_rate_paise / 100).toFixed(0)} / night
                            </p>
                          </div>
                        </div>
                      </label>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Booking Summary & Guest Form */}
            {availability.available_rooms.length > 0 && (
              <div className="lg:col-span-5">
                <Card className="sticky top-6 p-6">
                  <h2 className="text-base font-semibold text-ink">
                    Booking Summary
                  </h2>
                  {selectedRoom && (
                    <div className="mt-3 rounded-xl border border-border-warm bg-ivory/70 p-4 text-sm">
                      <div className="flex justify-between font-semibold text-ink">
                        <span>
                          Room {selectedRoom.room_number} ·{" "}
                          {selectedRoom.room_type_name}
                        </span>
                        <span>
                          ₹
                          {(selectedRoom.estimated_total_paise / 100).toFixed(0)}
                        </span>
                      </div>
                      <p className="mt-1 text-xs text-ink-muted">
                        {availability.arrival_date} →{" "}
                        {availability.departure_date} · {availability.nights}{" "}
                        night(s) · {availability.guests} guest(s)
                      </p>
                    </div>
                  )}

                  <form onSubmit={handleReserve} className="mt-5 space-y-3.5">
                    <div>
                      <label
                        htmlFor="guest-name"
                        className="block text-xs font-medium text-ink"
                      >
                        Full name
                      </label>
                      <input
                        id="guest-name"
                        type="text"
                        required
                        placeholder="Asha Verma"
                        value={guestName}
                        onChange={(e) => setGuestName(e.target.value)}
                        className="mt-1 h-10 w-full rounded-lg border border-border-warm bg-surface px-3 text-sm"
                      />
                    </div>
                    <div>
                      <label
                        htmlFor="guest-email"
                        className="block text-xs font-medium text-ink"
                      >
                        Email (optional)
                      </label>
                      <input
                        id="guest-email"
                        type="email"
                        placeholder="guest@example.com"
                        value={guestEmail}
                        onChange={(e) => setGuestEmail(e.target.value)}
                        className="mt-1 h-10 w-full rounded-lg border border-border-warm bg-surface px-3 text-sm"
                      />
                    </div>
                    <div>
                      <label
                        htmlFor="guest-phone"
                        className="block text-xs font-medium text-ink"
                      >
                        Phone (optional)
                      </label>
                      <input
                        id="guest-phone"
                        type="tel"
                        placeholder="+91 98..."
                        value={guestPhone}
                        onChange={(e) => setGuestPhone(e.target.value)}
                        className="mt-1 h-10 w-full rounded-lg border border-border-warm bg-surface px-3 text-sm"
                      />
                    </div>

                    <Button
                      type="submit"
                      disabled={booking || !selectedRoomId}
                      className="mt-2 w-full"
                    >
                      {booking ? "Confirming reservation..." : "Confirm reservation"}
                    </Button>
                    <p className="flex items-center justify-center gap-1.5 text-[11px] text-ink-muted">
                      <IconShield className="h-3.5 w-3.5 text-forest" />
                      Protected by idempotent room reservation locks
                    </p>
                  </form>
                </Card>
              </div>
            )}
          </section>
        )}

        {/* Property Booking Assistant */}
        <Card className="p-6">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <div className="flex items-center gap-2">
                <IconSparkles className="h-4 w-4 text-gold" />
                <h2 className="text-base font-semibold text-ink">
                  Booking &amp; Property Assistant
                </h2>
              </div>
              <p className="mt-1 text-xs text-ink-muted">
                Ask about hotel policies, check live dates, or prepare a stay
                reservation for your review.
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              {[
                "What are check-in and breakfast timings?",
                `Check availability from ${arrival} to ${departure} for ${guests} guests`,
              ].map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  disabled={chatBusy}
                  onClick={() => void sendAssistantMessage(prompt)}
                  className="rounded-full border border-border-warm bg-ivory px-3 py-1 text-xs text-ink-muted hover:border-forest/40 hover:text-ink cursor-pointer"
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>

          {chatTurns.length > 0 && (
            <div className="mt-4 space-y-3 rounded-xl border border-border-warm bg-ivory/60 p-4">
              {chatTurns.map((turn, idx) => (
                <div
                  key={idx}
                  className={`flex flex-col ${
                    turn.role === "user" ? "items-end" : "items-start"
                  }`}
                >
                  <div
                    className={`max-w-xl rounded-2xl px-4 py-2.5 text-sm ${
                      turn.role === "user"
                        ? "bg-forest text-white"
                        : "border border-border-warm bg-surface text-ink"
                    }`}
                  >
                    <p className="whitespace-pre-line">{turn.text}</p>
                    {turn.pendingActions && turn.pendingActions.length > 0 && (
                      <div className="mt-3 flex flex-wrap gap-2 border-t border-border-warm pt-2.5">
                        {turn.pendingActions.map((act) => (
                          <Button
                            key={act.action_id}
                            type="button"
                            size="sm"
                            variant="accent"
                            disabled={chatBusy}
                            onClick={() =>
                              void sendAssistantMessage(
                                `Confirm ${act.action_id}`,
                                act.action_id,
                              )
                            }
                          >
                            Confirm: {act.summary}
                          </Button>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}

          <form
            onSubmit={(e) => {
              e.preventDefault();
              void sendAssistantMessage(chatMsg);
            }}
            className="mt-4 flex flex-col gap-2 sm:flex-row"
          >
            <input
              type="text"
              placeholder="e.g. Check availability from 2026-12-20 to 2026-12-22 for 2 guests"
              value={chatMsg}
              onChange={(e) => setChatMsg(e.target.value)}
              className="h-10 flex-1 rounded-lg border border-border-warm bg-surface px-3 text-sm"
            />
            <Button type="submit" disabled={chatBusy}>
              {chatBusy ? "Sending..." : "Ask"}
            </Button>
          </form>
        </Card>
      </main>
    </div>
  );
}
