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
import { hotelDate, shiftDate } from "@/lib/hotelDate";
import { hotelDisplayName } from "@/lib/hotelDisplayName";
import { BookingOptions, type BookingOption } from "./BookingOptions";

interface AvailableRoom {
  room_id: string;
  room_number: string;
  room_type_id: string;
  room_type_name: string;
  capacity: number;
  nightly_rate_paise: number;
  nights: number;
  estimated_total_paise: number;
  amenities?: string[];
}

interface AvailabilityResponse {
  hotel_name: string;
  hotel_slug: string;
  currency: string;
  timezone?: string;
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
  extra_beds?: number;
  status: string;
}

interface GroupConfirmation {
  booking_reference: string;
  hotel_name: string;
  arrival_date: string;
  departure_date: string;
  guests: number;
  currency: string;
  total_paise: number;
  rooms: BookingConfirmation[];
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
  source_url?: string | null;
}

interface AssistantChatTurn {
  role: "user" | "assistant";
  text: string;
  pendingActions?: BookingAssistantPending[];
  sourceUrl?: string;
}

const DEMO_SLUG = "banyan-courtyard-demo";

const demoRooms: Record<string, { image: string; description: string; amenities: string }> = {
  standard: { image: "/demo/banyan-standard.webp", description: "A quiet courtyard retreat for a short stay.", amenities: "Wi-Fi · In-room dining" },
  deluxe: { image: "/demo/banyan-deluxe.webp", description: "A larger room with space to unwind between outings.", amenities: "Wi-Fi · Courtyard access · In-room dining" },
  "courtyard suite": { image: "/demo/banyan-suite.webp", description: "A spacious stay for families and small groups.", amenities: "Wi-Fi · Courtyard access · In-room dining" },
};

function formatMoney(paise: number, currency: string) {
  return new Intl.NumberFormat("en-IN", { style: "currency", currency, minimumFractionDigits: 0 }).format(paise / 100);
}

function groupRoomOffers(rooms: AvailableRoom[]) {
  const offers = new Map<string, AvailableRoom[]>();
  for (const room of rooms) {
    const key = JSON.stringify([room.room_type_id, room.capacity, room.nightly_rate_paise,
      room.estimated_total_paise, [...(room.amenities ?? [])].sort()]);
    const offer = offers.get(key);
    if (offer) offer.push(room);
    else offers.set(key, [room]);
  }
  return [...offers.values()].map((offer) => offer.sort((a, b) =>
    a.room_number.localeCompare(b.room_number, "en", { numeric: true }) || a.room_id.localeCompare(b.room_id)))
    .sort(([a], [b]) => a.nightly_rate_paise - b.nightly_rate_paise || a.room_type_name.localeCompare(b.room_type_name));
}

function quoteRoomQuantity(offer: AvailableRoom[], quantity: number, stay: AvailabilityResponse): BookingOption {
  const base = Math.floor(stay.guests / quantity);
  const rooms = offer.slice(0, quantity).map((room, index) => ({
    ...room,
    guests: base + Number(index < stay.guests % quantity),
    arrival_date: stay.arrival_date,
    departure_date: stay.departure_date,
    total_paise: room.estimated_total_paise,
  }));
  return { kind: "group", priority: "room_fit", arrival_date: stay.arrival_date, departure_date: stay.departure_date,
    rooms, total_paise: rooms.reduce((total, room) => total + room.total_paise, 0) };
}

export default function PublicBookingPage() {
  const params = useParams<{ slug: string }>();
  const slug = params?.slug ?? "";
  const isDemo = slug === DEMO_SLUG;
  const defaultTimeZone = isDemo ? "Asia/Kolkata" : undefined;

  const [arrival, setArrival] = useState("");
  const [departure, setDeparture] = useState("");
  const [hotelTimeZone, setHotelTimeZone] = useState<string>();
  const [guestInput, setGuestInput] = useState("2");
  const guests = Number(guestInput);

  const [availability, setAvailability] = useState<AvailabilityResponse | null>(
    null,
  );
  const [selectedRoomId, setSelectedRoomId] = useState("");
  const [roomQuantity, setRoomQuantity] = useState(1);
  const [options, setOptions] = useState<BookingOption[]>([]);
  const [selectedOption, setSelectedOption] = useState<BookingOption | null>(null);
  const [optionsError, setOptionsError] = useState(false);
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
  const [confirmation, setConfirmation] = useState<BookingConfirmation | GroupConfirmation | null>(
    null,
  );

  const [chatMsg, setChatMsg] = useState("");
  const [chatConvId, setChatConvId] = useState<string | null>(null);
  const [chatBusy, setChatBusy] = useState(false);
  const [chatTurns, setChatTurns] = useState<AssistantChatTurn[]>([]);
  const activeSearch = useRef<AbortController | null>(null);
  const bookingInFlight = useRef(false);
  const assistantInFlight = useRef(false);
  const bookingKeys = useRef(new Map<string, string>());
  const confirmationHeading = useRef<HTMLHeadingElement>(null);
  const criteria = `${slug}:${arrival}:${departure}:${guests}`;
  const quoteCurrent = checkedCriteria === criteria;
  const roomOffers = availability ? groupRoomOffers(availability.available_rooms) : [];
  const selectedOffer = roomOffers.find(([room]) => room.room_id === selectedRoomId);
  const selectedRoom = selectedOption ? null : selectedOffer?.[0];
  const checkoutOption = selectedOption ?? (roomQuantity > 1 && selectedOffer && availability
    ? quoteRoomQuantity(selectedOffer, roomQuantity, availability) : null);

  const runSearch = useCallback(
    async (aDate: string, dDate: string, guestCount: number) => {
      if (!slug) return;
      activeSearch.current?.abort();
      const controller = new AbortController();
      activeSearch.current = controller;
      setError(null);
      setBookingError(null);
      setConfirmation(null);
      setOptions([]);
      setOptionsError(false);
      setSelectedOption(null);
      setRoomQuantity(1);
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
        setHotelTimeZone(res.timezone);
        setAvailability(res);
        setCheckedCriteria(`${slug}:${aDate}:${dDate}:${guestCount}`);
        setSelectedRoomId(groupRoomOffers(res.available_rooms)[0]?.[0].room_id ?? "");
        if (res.available_rooms.length === 0 || guestCount > 1) {
          try {
            const recovery = await apiFetch<{ options: BookingOption[] }>(
              `/api/v1/public/${encodeURIComponent(slug)}/booking-options?${qs.toString()}`,
              { signal: controller.signal },
            );
            if (!controller.signal.aborted) setOptions(res.available_rooms.length === 0
              ? recovery.options : recovery.options.filter((option) => option.kind === "group" || option.kind === "extra_bed"));
          } catch {
            if (!controller.signal.aborted) setOptionsError(true);
          }
        }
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
    const today = hotelDate(defaultTimeZone);
    const firstDay = shiftDate(today, 1);
    const lastDay = shiftDate(today, 3);
    setArrival(firstDay);
    setDeparture(lastDay);
    setGuestInput("2");
    setHotelName("");
    setHotelTimeZone(undefined);
    setAvailability(null);
    void runSearch(firstDay, lastDay, 2);
    return () => activeSearch.current?.abort();
  }, [defaultTimeZone, runSearch]);

  const today = arrival && (hotelTimeZone || defaultTimeZone)
    ? hotelDate(hotelTimeZone ?? defaultTimeZone) : undefined;

  useEffect(() => {
    if (confirmation) confirmationHeading.current?.focus();
  }, [confirmation]);

  async function handleSearch(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (bookingInFlight.current) return;
    if (today && arrival < today) {
      setError("Choose an arrival on or after today at the hotel.");
      return;
    }
    if (departure <= arrival) {
      setError("Check-out must be after check-in.");
      return;
    }
    await runSearch(arrival, departure, guests);
  }

  function selectRecovery(option: BookingOption) {
    if (option.kind === "flexible") {
      setArrival(option.arrival_date);
      setDeparture(option.departure_date);
      void runSearch(option.arrival_date, option.departure_date, guests);
      return;
    }
    setSelectedOption(option);
    setRoomQuantity(1);
    setBookingError(null);
  }

  async function handleReserve(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (bookingInFlight.current || !quoteCurrent || !availability || (!selectedRoom && !checkoutOption)) return;
    const guest = guestName.trim();
    if (!guest) {
      setBookingError("Enter your full name to confirm the reservation.");
      return;
    }
    const body = JSON.stringify({
      ...(checkoutOption ? {
        rooms: checkoutOption.rooms.map(({ room_id, arrival_date, departure_date, guests, extra_beds }) => ({ room_id, arrival_date, departure_date, guests, extra_beds: extra_beds ?? 0 })),
        expected_total_paise: checkoutOption.total_paise,
      } : { room_id: selectedRoomId }),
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
      const res = await apiFetch<BookingConfirmation | GroupConfirmation>(
        `/api/v1/public/${encodeURIComponent(slug)}/${checkoutOption ? "booking-groups" : "reservations"}`,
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
          ? "This option is no longer available for your full stay. Search these dates again to choose another option."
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
    if (!text.trim() || !slug || assistantInFlight.current) return;
    assistantInFlight.current = true;
    const started = performance.now();
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 25_000);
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
          signal: controller.signal,
          body: JSON.stringify({
            message: text.trim(),
            conversation_id: chatConvId,
            prior_user_turns: chatTurns.filter((turn) => turn.role === "user").slice(-4).map((turn) => turn.text.slice(0, 1000)),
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
          sourceUrl: res.source_url === "/guest/access" ? res.source_url : undefined,
        },
      ]);
    } catch (err) {
      setChatError(controller.signal.aborted ? (confirmActionId
        ? "Confirmation is taking longer than expected. Use the same confirmation button to check this request."
        : "The assistant took too long to answer. Try your question again, or use Search rooms for live availability.")
        : err instanceof Error ? err.message : "Assistant request failed");
      if (!confirmActionId) setChatMsg(text.trim());
    } finally {
      window.clearTimeout(timeout);
      assistantInFlight.current = false;
      setChatBusy(false);
      performance.clearMeasures("stayos-booking-assistant");
      performance.measure("stayos-booking-assistant", { start: started, end: performance.now() });
    }
  }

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
              {isDemo && <p className="text-xs font-semibold uppercase tracking-[0.18em] text-gold">Fictional property</p>}
              <h1 id="property-title" className="mt-3 text-balance font-editorial text-4xl leading-tight tracking-tight sm:text-5xl">
                {hotelName ? hotelDisplayName(hotelName) : isDemo ? "The Banyan Courtyard" : "Reserve Your Stay"}
              </h1>
              <p className="mt-3 max-w-md text-sm leading-relaxed text-white/80 sm:text-base">
                {isDemo ? "A courtyard retreat with breakfast, in-room dining and help just a tap away throughout your stay." : "Choose your dates and reserve directly with the hotel."}
              </p>
              {isDemo && <p className="mt-5 text-xs font-medium text-white/80">Courtyard breakfast · Guest Wi-Fi · Room service</p>}
            </div>
            {isDemo && <figure className="relative min-h-48 overflow-hidden bg-forest-soft sm:min-h-56">
              <Image src="/demo/banyan-courtyard.webp" alt="Illustration of the fictional property's courtyard" fill preload sizes="(min-width: 768px) 52vw, 100vw" className="object-cover" />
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
                min={today}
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
                min={arrival ? shiftDate(arrival, 1) : undefined}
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
                value={guestInput}
                onChange={(e) => setGuestInput(e.target.value === "" ? "" : String(Number(e.target.value)))}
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

        {confirmation && "rooms" in confirmation && (
          <Card className="print-document border-emerald-200 bg-emerald-50/70 p-6 sm:p-8">
            <Badge variant="success">Confirmed</Badge>
            <h2 ref={confirmationHeading} tabIndex={-1} className="mt-2 font-editorial text-3xl text-emerald-950">Booking confirmed</h2>
            <p className="mt-2 text-sm text-emerald-900">{hotelDisplayName(confirmation.hotel_name)} · {confirmation.arrival_date} to {confirmation.departure_date} · {confirmation.guests} guests</p>
            <p className="mt-3 text-sm text-ink">Booking reference <strong className="font-mono">{confirmation.booking_reference}</strong></p>
            <ul className="mt-3 divide-y divide-emerald-200 text-sm">
              {confirmation.rooms.map((room) => <li key={room.id} className="py-2">
                <p className="font-medium">Room {room.room_number} · {room.room_type_name} · {room.guests_count} {room.guests_count === 1 ? "guest" : "guests"}</p>
                {!!room.extra_beds && <p className="text-ink-muted">{room.extra_beds} {room.extra_beds === 1 ? "extra bed" : "extra beds"}</p>}
                <p className="text-ink-muted">{room.arrival_date} to {room.departure_date} · {formatMoney(room.estimated_total_paise, confirmation.currency)} · {room.booking_reference}</p>
              </li>)}
            </ul>
            <p className="mt-3 font-semibold text-ink">{formatMoney(confirmation.total_paise, confirmation.currency)} total</p>
            <Button type="button" variant="secondary" className="mt-4 print:hidden" onClick={() => window.print()}>Print booking confirmation</Button>
          </Card>
        )}

        {confirmation && !("rooms" in confirmation) && (
          <Card className="print-document border-emerald-200 bg-emerald-50/70 p-6 sm:p-8">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <Badge variant="success"><span aria-hidden="true" className="inline-block motion-safe:animate-[booking-confirmation_450ms_ease-out_both]">✓</span> Confirmed</Badge>
                <h2 ref={confirmationHeading} tabIndex={-1} className="mt-2 scroll-mt-6 font-editorial text-3xl text-emerald-950">
                  Reservation Confirmed
                </h2>
                <p className="mt-1 text-sm text-emerald-900">
                  Your room at {hotelDisplayName(confirmation.hotel_name)} is reserved. Bring this reference to reception on your arrival date. After check-in, reception will provide the room QR and a one-time guest portal code.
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
                <>
                  <p className="text-sm text-ink-muted">No single room fits {availability.guests} {availability.guests === 1 ? "guest" : "guests"} for the entire requested stay.</p>
                  {!options.length && (optionsError ? (
                    <ErrorBanner message="We couldn't check booking alternatives. Try again." onRetry={() => void runSearch(arrival, departure, guests)} />
                  ) : <EmptyState icon={<IconBed className="h-5 w-5" />} title="No bookable alternatives found" description="Try another date range for the same number of guests." />)}
                </>
              ) : (
                <fieldset className="min-w-0 space-y-3" disabled={booking}>
                  <legend className="sr-only">Choose a room category</legend>
                  {roomOffers.map((offer) => {
                    const [room] = offer;
                    const selected = !selectedOption && selectedRoomId === room.room_id;
                    const maxQuantity = Math.min(offer.length, availability.guests);
                    const presentation = isDemo ? demoRooms[room.room_type_name.toLowerCase()] : undefined;
                    return (
                      <div
                        key={room.room_id}
                        className={`flex cursor-pointer flex-col overflow-hidden rounded-panel border sm:flex-row ${
                          selected
                            ? "border-forest bg-surface ring-2 ring-forest/15"
                            : "border-border-warm bg-surface hover:border-forest/40"
                        }`}
                      >
                        {presentation && <span className="relative block aspect-[2/1] shrink-0 bg-forest-soft sm:aspect-auto sm:w-40">
                          <Image src={presentation.image} alt={`${room.room_type_name} room illustration`} fill sizes="(min-width: 640px) 160px, 100vw" className="object-cover" />
                        </span>}
                        <div className="flex min-w-0 grow flex-wrap items-start justify-between gap-4 p-4">
                          <label className="flex cursor-pointer items-start gap-3">
                            <input
                              type="radio"
                              name="room_id"
                              value={room.room_id}
                              checked={selected}
                              onChange={() => {
                                setSelectedRoomId(room.room_id);
                                setSelectedOption(null);
                                setRoomQuantity(1);
                                setBookingError(null);
                              }}
                              className="mt-1 accent-forest"
                            />
                            <div>
                              <div className="flex flex-wrap items-center gap-2">
                                <span className="text-base font-semibold text-ink">
                                  {room.room_type_name}
                                </span>
                                <Badge variant={selected ? "forest" : "neutral"}>
                                  {offer.length} {offer.length === 1 ? "room" : "rooms"} available
                                </Badge>
                              </div>
                              <p className="mt-2 text-xs text-ink-muted">Up to {room.capacity} guests per room</p>
                              {presentation && <>
                                <p className="mt-1 text-sm text-ink">{presentation.description}</p>
                              </>}
                              <p className="mt-1 text-xs text-ink-muted">{room.amenities?.join(" · ") || presentation?.amenities}</p>
                            </div>
                          </label>
                          <div className="text-right">
                            <p className="text-lg font-semibold text-ink">
                              {formatMoney(room.nightly_rate_paise, currency)}
                            </p>
                            <p className="text-xs text-ink-muted">
                              per night
                            </p>
                            {selected && maxQuantity > 1 && (
                              <label className="mt-2 flex items-center justify-end gap-2 text-xs text-ink-muted">
                                Rooms
                                <select aria-label="Rooms" className="rounded-control border border-border-warm bg-surface p-1 text-ink"
                                  value={roomQuantity} disabled={!quoteCurrent}
                                  onChange={(event) => { setRoomQuantity(Number(event.target.value)); setBookingError(null); }}>
                                  {Array.from({ length: maxQuantity }, (_, i) => <option key={i + 1}>{i + 1}</option>)}
                                </select>
                              </label>
                            )}
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </fieldset>
              )}
              {options.length > 0 && (
                <section className="space-y-3" aria-label="Other ways to stay">
                  {roomOffers.length > 0 && <h3 className="font-semibold text-ink">Other ways to stay</h3>}
                  <BookingOptions options={options} selected={selectedOption} disabled={booking || !quoteCurrent}
                    money={(paise) => formatMoney(paise, currency)} showImages={isDemo}
                    imageForRoom={(name) => demoRooms[name.toLowerCase()]?.image} selectOption={selectRecovery} />
                </section>
              )}
            </div>

            {/* Booking Summary & Guest Form */}
            {(availability.available_rooms.length > 0 || selectedOption) && (
              <div className="lg:col-span-5">
                <Card className="sticky top-6 p-6">
                  <h2 className="font-editorial text-2xl text-ink">
                    Booking Summary
                  </h2>
                  {selectedRoom && !checkoutOption && (
                    <div className="mt-3 rounded-xl border border-border-warm bg-ivory/70 p-4 text-sm">
                      <div className="flex flex-wrap justify-between gap-2 font-semibold text-ink">
                        <span>
                          {selectedRoom.room_type_name} · proposed room {selectedRoom.room_number}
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
                  {checkoutOption && <div className="mt-3 rounded-panel border border-border-warm bg-ivory p-4 text-sm">
                    <p className="font-semibold">{checkoutOption.kind === "split" ? "Two room segments · one transfer" : `${checkoutOption.rooms.length} ${checkoutOption.rooms.length === 1 ? "room" : "rooms"}`} · {availability.guests} guests</p>
                    <p className="mt-1 text-ink-muted">{checkoutOption.arrival_date} to {checkoutOption.departure_date}</p>
                    <p className="mt-2 text-xs font-medium text-ink-muted">Proposed allocation. Room assignments are confirmed when you book.</p>
                    <ul className="mt-2 space-y-1 text-xs">
                      {checkoutOption.rooms.map((room) => <li key={`${room.room_id}:${room.arrival_date}`}>
                        {room.room_type_name} · Room {room.room_number} · {room.guests} {room.guests === 1 ? "guest" : "guests"}
                        {(room.extra_beds ?? 0) > 0 && ` · ${room.extra_beds} extra bed`}
                        {checkoutOption.kind === "split" && ` · ${room.arrival_date} to ${room.departure_date}`}
                      </li>)}
                    </ul>
                    {checkoutOption.kind !== "split" && <p className="mt-2 text-xs text-ink-muted">
                      {formatMoney(checkoutOption.rooms.reduce((sum, room) => sum + room.nightly_rate_paise, 0), currency)} combined per night
                    </p>}
                    <p className="mt-1 font-semibold">{formatMoney(checkoutOption.total_paise, currency)} total</p>
                  </div>}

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
                      disabled={booking || (!selectedRoomId && !selectedOption) || !quoteCurrent}
                      className="mt-2 w-full"
                    >
                      {booking ? "Confirming reservation..." : checkoutOption ? "Confirm booking option" : "Confirm reservation"}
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
                "How do I find my QR?",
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
                    {turn.sourceUrl && <Link href={turn.sourceUrl} className="mt-2 inline-block text-xs font-medium text-forest underline">Guest access guide</Link>}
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
          {chatBusy && <p role="status" className="mt-3 text-sm text-ink-muted">Checking your question…</p>}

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
