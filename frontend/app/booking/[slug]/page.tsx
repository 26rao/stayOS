"use client";

import Image from "next/image";
import Link from "next/link";
import { useParams } from "next/navigation";
import { FormEvent, useCallback, useEffect, useRef, useState } from "react";

import {
  IconBed,
  IconCalendar,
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
import { ApiError, apiFetch } from "@/lib/api";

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

const DEMO_SLUG = "banyan-courtyard-demo";

function stayDate(days: number, isDemo: boolean): string {
  const localDate = new Intl.DateTimeFormat("en-CA", {
    timeZone: isDemo ? "Asia/Kolkata" : undefined,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
  const d = new Date(`${localDate}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

const demoRooms: Record<string, { image: string; description: string; amenities: string }> = {
  standard: { image: "/demo/banyan-standard.webp", description: "A quiet courtyard retreat for a short stay.", amenities: "Wi-Fi · In-room dining" },
  deluxe: { image: "/demo/banyan-deluxe.webp", description: "A larger room with space to unwind between outings.", amenities: "Wi-Fi · Courtyard access · In-room dining" },
  "courtyard suite": { image: "/demo/banyan-suite.webp", description: "A spacious stay for families and small groups.", amenities: "Wi-Fi · Courtyard access · In-room dining" },
};

function formatMoney(paise: number, currency: string) {
  return new Intl.NumberFormat("en-IN", { style: "currency", currency, minimumFractionDigits: 0 }).format(paise / 100);
}

export default function PublicBookingPage() {
  const params = useParams<{ slug: string }>();
  const slug = params?.slug ?? "";
  const isDemo = slug === DEMO_SLUG;

  const [arrival, setArrival] = useState("");
  const [departure, setDeparture] = useState("");
  const [guests, setGuests] = useState(2);

  const [availability, setAvailability] = useState<AvailabilityResponse | null>(
    null,
  );
  const [selectedRoomId, setSelectedRoomId] = useState("");
  const [guestName, setGuestName] = useState("");
  const [guestEmail, setGuestEmail] = useState("");
  const [guestPhone, setGuestPhone] = useState("");

  const [searching, setSearching] = useState(false);
  const [checkedCriteria, setCheckedCriteria] = useState("");
  const [hotelName, setHotelName] = useState("");
  const [booking, setBooking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [bookingError, setBookingError] = useState<string | null>(null);
  const [chatError, setChatError] = useState<string | null>(null);
  const [confirmation, setConfirmation] = useState<BookingConfirmation | null>(
    null,
  );

  const [chatMsg, setChatMsg] = useState("");
  const [chatConvId, setChatConvId] = useState<string | null>(null);
  const [chatBusy, setChatBusy] = useState(false);
  const [chatTurns, setChatTurns] = useState<AssistantChatTurn[]>([]);
  const activeSearch = useRef<AbortController | null>(null);
  const bookingInFlight = useRef(false);
  const bookingKeys = useRef(new Map<string, string>());
  const confirmationHeading = useRef<HTMLHeadingElement>(null);
  const criteria = `${slug}:${arrival}:${departure}:${guests}`;
  const quoteCurrent = checkedCriteria === criteria;

  const runSearch = useCallback(
    async (aDate: string, dDate: string, guestCount: number) => {
      if (!slug) return;
      activeSearch.current?.abort();
      const controller = new AbortController();
      activeSearch.current = controller;
      setError(null);
      setBookingError(null);
      setConfirmation(null);
      setCheckedCriteria("");
      setSearching(true);
      try {
        const qs = new URLSearchParams({
          arrival: aDate,
          departure: dDate,
          guests: String(guestCount),
        });
        const res = await apiFetch<AvailabilityResponse>(
          `/api/v1/public/${encodeURIComponent(slug)}/availability?${qs.toString()}`,
          { signal: controller.signal },
        );
        if (controller.signal.aborted) return;
        setHotelName(res.hotel_name);
        setAvailability(res);
        setCheckedCriteria(`${slug}:${aDate}:${dDate}:${guestCount}`);
        setSelectedRoomId(res.available_rooms[0]?.room_id ?? "");
      } catch (err) {
        if (controller.signal.aborted) return;
        setError(
          err instanceof Error ? err.message : "Could not check availability",
        );
        setAvailability(null);
      } finally {
        if (!controller.signal.aborted) setSearching(false);
      }
    },
    [slug],
  );

  useEffect(() => {
    const firstDay = stayDate(1, isDemo);
    const lastDay = stayDate(3, isDemo);
    setArrival(firstDay);
    setDeparture(lastDay);
    setGuests(2);
    setHotelName("");
    setAvailability(null);
    void runSearch(firstDay, lastDay, 2);
    return () => activeSearch.current?.abort();
  }, [isDemo, runSearch]);

  useEffect(() => {
    if (confirmation) confirmationHeading.current?.focus();
  }, [confirmation]);

  async function handleSearch(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (bookingInFlight.current) return;
    if (departure <= arrival) {
      setError("Check-out must be after check-in.");
      return;
    }
    await runSearch(arrival, departure, guests);
  }

  async function handleReserve(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (bookingInFlight.current || !quoteCurrent || !availability || !selectedRoomId) return;
    const guest = guestName.trim();
    if (!guest) {
      setBookingError("Enter your full name to confirm the reservation.");
      return;
    }
    const body = JSON.stringify({
      room_id: selectedRoomId,
      arrival_date: availability.arrival_date,
      departure_date: availability.departure_date,
      guests: availability.guests,
      guest_name: guest,
      guest_email: guestEmail.trim() || null,
      guest_phone: guestPhone.trim() || null,
    });
    const request = `${slug}:${body}`;
    const idempotencyKey = bookingKeys.current.get(request) ?? (
      crypto.randomUUID?.() ?? `${Date.now()}-${Math.random()}`
    );
    bookingKeys.current.set(request, idempotencyKey);
    bookingInFlight.current = true;
    setBookingError(null);
    setBooking(true);
    try {
      const res = await apiFetch<BookingConfirmation>(
        `/api/v1/public/${encodeURIComponent(slug)}/reservations`,
        {
          method: "POST",
          headers: { "Idempotency-Key": idempotencyKey },
          body,
        },
      );
      setConfirmation(res);
    } catch (err) {
      if (err instanceof ApiError && err.status > 0 && err.status < 500) {
        setBookingError(err.code === "room_unavailable"
          ? "This room is no longer available for your full stay. Search these dates again to choose another room."
          : err.code === "idempotency_conflict" ? "This request conflicts with an earlier booking attempt. Check your previous confirmation before starting another booking." : err.message);
      } else {
        setBookingError("We couldn't verify your confirmation. Select Confirm reservation again to check the same request.");
      }
    } finally {
      bookingInFlight.current = false;
      setBooking(false);
    }
  }

  async function sendAssistantMessage(text: string, confirmActionId?: string) {
    if (!text.trim() || !slug) return;
    setChatError(null);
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
      setChatError(err instanceof Error ? err.message : "Assistant request failed");
    } finally {
      setChatBusy(false);
    }
  }

  const selectedRoom =
    availability?.available_rooms.find((r) => r.room_id === selectedRoomId) ??
    null;
  const currency = availability?.currency ?? "INR";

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
              Guest access
            </Link>
            <Link href="/login" className="text-ink-muted hover:text-ink">
              Staff Sign In
            </Link>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl space-y-8 px-5 py-8 sm:px-8">
        <section aria-labelledby="property-title" className="overflow-hidden rounded-panel border border-border-warm bg-surface">
          <div className={isDemo ? "grid md:grid-cols-[0.9fr_1.1fr]" : ""}>
            <div className="flex flex-col justify-center bg-forest p-6 text-white sm:p-9 lg:p-12">
              {isDemo && <p className="text-xs font-semibold uppercase tracking-[0.18em] text-gold">Fictional demo property</p>}
              <h1 id="property-title" className="mt-3 text-balance font-editorial text-4xl leading-tight tracking-tight sm:text-5xl">
                {hotelName || (isDemo ? "The Banyan Courtyard" : "Reserve Your Stay")}
              </h1>
              <p className="mt-3 max-w-md text-sm leading-relaxed text-white/80 sm:text-base">
                {isDemo ? "A courtyard retreat with breakfast, in-room dining and help just a tap away throughout your stay." : "Choose your dates and reserve directly with the hotel."}
              </p>
              {isDemo && <p className="mt-5 text-xs font-medium text-white/80">Courtyard breakfast · Guest Wi-Fi · Room service</p>}
            </div>
            {isDemo && <figure className="relative min-h-48 overflow-hidden bg-forest-soft sm:min-h-56">
              <Image src="/demo/banyan-courtyard.webp" alt="Illustration of the fictional property's courtyard" fill preload sizes="(min-width: 768px) 52vw, 100vw" className="object-cover" />
              <figcaption className="absolute bottom-3 right-3 rounded-control bg-forest px-2 py-1 text-xs text-white">Demo illustration</figcaption>
            </figure>}
          </div>

          {/* Search Bar */}
          <form
            onSubmit={handleSearch}
            className="grid gap-4 p-5 text-ink sm:grid-cols-2 sm:p-7 lg:grid-cols-4 lg:items-end"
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
                disabled={booking}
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
                disabled={booking}
                min={arrival || undefined}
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
                disabled={booking}
                value={guests}
                onChange={(e) => setGuests(Number(e.target.value))}
                className="mt-1.5 h-10 w-full rounded-lg border border-border-warm bg-surface px-3 text-sm text-ink"
              />
            </div>
            <Button type="submit" disabled={searching || booking || !arrival || !departure} className="w-full self-end">
              {searching ? "Checking rooms..." : "Search rooms"}
            </Button>
          </form>
        </section>

        {error && (
          <ErrorBanner
            message={error}
            onRetry={departure > arrival ? () => void runSearch(arrival, departure, guests) : undefined}
          />
        )}

        {confirmation && (
          <Card className="print-document border-emerald-200 bg-emerald-50/70 p-6 sm:p-8">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <Badge variant="success"><span aria-hidden="true" className="inline-block motion-safe:animate-[booking-confirmation_450ms_ease-out_both]">✓</span> Confirmed</Badge>
                <h2 ref={confirmationHeading} tabIndex={-1} className="mt-2 scroll-mt-6 font-editorial text-3xl text-emerald-950">
                  Reservation Confirmed
                </h2>
                <p className="mt-1 text-sm text-emerald-900">
                  Your room at {confirmation.hotel_name} is reserved. Bring this reference to reception on your arrival date. After check-in, reception will provide the room QR and a one-time guest portal code.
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
                  {formatMoney(confirmation.nightly_rate_snapshot, currency)}/night
                </dd>
              </div>
              <div>
                <dt className="text-xs text-emerald-800">Estimated Total</dt>
                <dd className="mt-0.5 font-semibold">
                  {formatMoney(confirmation.estimated_total_paise, currency)}
                </dd>
              </div>
            </dl>
            <Button type="button" variant="secondary" className="mt-4 print:hidden" onClick={() => window.print()}>Print booking confirmation</Button>
          </Card>
        )}

        {searching && (
          <div role="status" aria-label="Checking room availability" className="grid gap-6 lg:grid-cols-12">
            <div className="space-y-3 lg:col-span-7">
              <Skeleton className="h-28 w-full" />
              <Skeleton className="h-28 w-full" />
            </div>
            <div className="lg:col-span-5">
              <Skeleton className="h-64 w-full" />
            </div>
          </div>
        )}

        {availability && !searching && !confirmation && (
          <section className="grid gap-6 lg:grid-cols-12">
            <div className="space-y-4 lg:col-span-7">
              <div className="flex items-center justify-between">
                <h2 className="font-editorial text-2xl text-ink">
                  Available Rooms ({availability.nights} nights)
                </h2>
                <span className="text-xs text-ink-muted">
                  {availability.available_rooms.length} available
                </span>
              </div>

              {availability.available_rooms.length === 0 ? (
                <EmptyState
                  icon={<IconBed className="h-5 w-5" />}
                  title="No rooms match your selected dates"
                  description={`No rooms accommodate ${availability.guests} guest(s) from ${availability.arrival_date} to ${availability.departure_date}. Try adjusting dates or guest count.`}
                />
              ) : (
                <fieldset className="min-w-0 space-y-3" disabled={booking}>
                  <legend className="sr-only">Choose an available room</legend>
                  {availability.available_rooms.map((room) => {
                    const selected = selectedRoomId === room.room_id;
                    const presentation = isDemo ? demoRooms[room.room_type_name.toLowerCase()] : undefined;
                    return (
                      <label
                        key={room.room_id}
                        className={`flex cursor-pointer flex-col overflow-hidden rounded-panel border sm:flex-row ${
                          selected
                            ? "border-forest bg-surface ring-2 ring-forest/15"
                            : "border-border-warm bg-surface hover:border-forest/40"
                        }`}
                      >
                        {presentation && <span className="relative block aspect-[2/1] shrink-0 bg-forest-soft sm:aspect-auto sm:w-40">
                          <Image src={presentation.image} alt={`${room.room_type_name} demo illustration`} fill sizes="(min-width: 640px) 160px, 100vw" className="object-cover" />
                          <span className="absolute bottom-2 left-2 rounded-control bg-forest px-2 py-1 text-[10px] text-white">Demo image</span>
                        </span>}
                        <div className="flex min-w-0 grow flex-wrap items-start justify-between gap-4 p-4">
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
                                  {room.room_type_name}
                                </span>
                                <Badge variant={selected ? "forest" : "neutral"}>
                                  Room {room.room_number}
                                </Badge>
                              </div>
                              <p className="mt-2 text-xs text-ink-muted">Up to {room.capacity} guests</p>
                              {presentation && <>
                                <p className="mt-1 text-sm text-ink">{presentation.description}</p>
                                <p className="mt-1 text-xs text-ink-muted">{presentation.amenities}</p>
                              </>}
                            </div>
                          </div>
                          <div className="text-right">
                            <p className="text-lg font-semibold text-ink">
                              {formatMoney(room.nightly_rate_paise, currency)}
                            </p>
                            <p className="text-xs text-ink-muted">
                              per night
                            </p>
                          </div>
                        </div>
                      </label>
                    );
                  })}
                </fieldset>
              )}
            </div>

            {/* Booking Summary & Guest Form */}
            {availability.available_rooms.length > 0 && (
              <div className="lg:col-span-5">
                <Card className="sticky top-6 p-6">
                  <h2 className="font-editorial text-2xl text-ink">
                    Booking Summary
                  </h2>
                  {selectedRoom && (
                    <div className="mt-3 rounded-xl border border-border-warm bg-ivory/70 p-4 text-sm">
                      <div className="flex flex-wrap justify-between gap-2 font-semibold text-ink">
                        <span>
                          Room {selectedRoom.room_number} ·{" "}
                          {selectedRoom.room_type_name}
                        </span>
                        <span>
                          {formatMoney(selectedRoom.estimated_total_paise, currency)}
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
                    {bookingError && <ErrorBanner message={bookingError} />}
                    {!quoteCurrent && <p role="status" className="rounded-control bg-gold-soft p-3 text-sm text-gold-ink">Search again to see rooms and prices for your new dates or guest count.</p>}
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
                        autoComplete="name"
                        disabled={booking}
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
                        autoComplete="email"
                        disabled={booking}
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
                        autoComplete="tel"
                        disabled={booking}
                        value={guestPhone}
                        onChange={(e) => setGuestPhone(e.target.value)}
                        className="mt-1 h-10 w-full rounded-lg border border-border-warm bg-surface px-3 text-sm"
                      />
                    </div>

                    <Button
                      type="submit"
                      disabled={booking || !selectedRoomId || !quoteCurrent}
                      className="mt-2 w-full"
                    >
                      {booking ? "Confirming reservation..." : "Confirm reservation"}
                    </Button>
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
                <IconSparkles className="h-4 w-4 text-gold-ink" />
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

          {chatError && <ErrorBanner message={chatError} className="mt-4" />}
          {chatTurns.length > 0 && (
            <div role="log" aria-label="Booking assistant conversation" className="mt-4 space-y-3 rounded-xl border border-border-warm bg-ivory/60 p-4">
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
              aria-label="Message the booking assistant"
              placeholder="Ask about your stay"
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
