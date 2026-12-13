"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { FormEvent, useState } from "react";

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

function todayOffset(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return d.toISOString().slice(0, 10);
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
  const [chatReply, setChatReply] = useState<BookingAssistantResponse | null>(
    null,
  );

  async function handleSearch(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    setConfirmation(null);
    setSearching(true);
    try {
      const qs = new URLSearchParams({
        arrival,
        departure,
        guests: String(guests),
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

  return (
    <main className="mx-auto max-w-3xl px-6 py-10">
      <Link
        href="/"
        className="text-sm font-medium text-slate-600 hover:text-slate-900"
      >
        ← StayOS Home
      </Link>
      <h1 className="mt-3 text-2xl font-semibold tracking-tight">
        Book a Stay {availability ? `at ${availability.hotel_name}` : ""}
      </h1>
      <p className="mt-1 text-sm text-slate-600">
        Property slug: <code className="font-mono">{slug}</code>
      </p>

      <form
        onSubmit={handleSearch}
        className="mt-6 grid gap-3 rounded-lg border border-slate-200 bg-white p-4 sm:grid-cols-4 sm:items-end"
      >
        <div>
          <label
            htmlFor="arrival"
            className="block text-xs font-medium text-slate-700"
          >
            Check-in
          </label>
          <input
            id="arrival"
            type="date"
            required
            value={arrival}
            onChange={(e) => setArrival(e.target.value)}
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
          />
        </div>
        <div>
          <label
            htmlFor="departure"
            className="block text-xs font-medium text-slate-700"
          >
            Check-out
          </label>
          <input
            id="departure"
            type="date"
            required
            value={departure}
            onChange={(e) => setDeparture(e.target.value)}
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
          />
        </div>
        <div>
          <label
            htmlFor="guests"
            className="block text-xs font-medium text-slate-700"
          >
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
            className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
          />
        </div>
        <button
          type="submit"
          disabled={searching}
          className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
        >
          {searching ? "Checking..." : "Search rooms"}
        </button>
      </form>

      {error && (
        <p
          role="alert"
          className="mt-4 rounded-md bg-red-50 px-4 py-2.5 text-sm text-red-700"
        >
          {error}
        </p>
      )}

      {confirmation && (
        <section className="mt-6 rounded-lg border border-emerald-200 bg-emerald-50 p-6">
          <h2 className="text-lg font-semibold text-emerald-900">
            Reservation Confirmed
          </h2>
          <p className="mt-1 text-sm text-emerald-800">
            Booking reference:{" "}
            <strong className="font-mono">
              {confirmation.booking_reference}
            </strong>
          </p>
          <dl className="mt-3 grid gap-2 text-sm text-emerald-900 sm:grid-cols-2">
            <div>
              Room: {confirmation.room_number} ({confirmation.room_type_name})
            </div>
            <div>
              Dates: {confirmation.arrival_date} → {confirmation.departure_date}{" "}
              ({confirmation.nights} nights)
            </div>
            <div>
              Locked rate: ₹
              {(confirmation.nightly_rate_snapshot / 100).toFixed(0)}/night
            </div>
            <div>
              Estimated total: ₹
              {(confirmation.estimated_total_paise / 100).toFixed(0)}
            </div>
          </dl>
        </section>
      )}

      {availability && !confirmation && (
        <section className="mt-6 space-y-6">
          {availability.available_rooms.length === 0 ? (
            <p className="rounded-lg border border-slate-200 bg-white p-6 text-sm text-slate-600">
              No rooms match {availability.guests} guest(s) for{" "}
              {availability.arrival_date} to {availability.departure_date}.
            </p>
          ) : (
            <form
              onSubmit={handleReserve}
              className="space-y-4 rounded-lg border border-slate-200 bg-white p-6"
            >
              <h2 className="text-base font-semibold">
                Available Rooms ({availability.nights} nights)
              </h2>

              <div className="grid gap-2 sm:grid-cols-2">
                {availability.available_rooms.map((room) => (
                  <label
                    key={room.room_id}
                    className={`flex cursor-pointer items-center justify-between rounded-md border p-3 text-sm ${
                      selectedRoomId === room.room_id
                        ? "border-slate-900 bg-slate-50"
                        : "border-slate-200"
                    }`}
                  >
                    <span className="flex items-center gap-2">
                      <input
                        type="radio"
                        name="room_id"
                        value={room.room_id}
                        checked={selectedRoomId === room.room_id}
                        onChange={() => setSelectedRoomId(room.room_id)}
                      />
                      <span>
                        <strong>Room {room.room_number}</strong> ·{" "}
                        {room.room_type_name} (up to {room.capacity})
                      </span>
                    </span>
                    <span className="font-medium">
                      ₹{(room.estimated_total_paise / 100).toFixed(0)}
                    </span>
                  </label>
                ))}
              </div>

              <div className="grid gap-3 pt-2 sm:grid-cols-3">
                <div>
                  <label
                    htmlFor="guest-name"
                    className="block text-xs font-medium text-slate-700"
                  >
                    Guest full name
                  </label>
                  <input
                    id="guest-name"
                    type="text"
                    required
                    value={guestName}
                    onChange={(e) => setGuestName(e.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
                  />
                </div>
                <div>
                  <label
                    htmlFor="guest-email"
                    className="block text-xs font-medium text-slate-700"
                  >
                    Email (optional)
                  </label>
                  <input
                    id="guest-email"
                    type="email"
                    value={guestEmail}
                    onChange={(e) => setGuestEmail(e.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
                  />
                </div>
                <div>
                  <label
                    htmlFor="guest-phone"
                    className="block text-xs font-medium text-slate-700"
                  >
                    Phone (optional)
                  </label>
                  <input
                    id="guest-phone"
                    type="tel"
                    value={guestPhone}
                    onChange={(e) => setGuestPhone(e.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
                  />
                </div>
              </div>

              <button
                type="submit"
                disabled={booking || !selectedRoomId}
                className="rounded-md bg-slate-900 px-5 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
              >
                {booking ? "Confirming..." : "Confirm reservation"}
              </button>
            </form>
          )}
        </section>
      )}

      <section className="mt-8 space-y-3 rounded-lg border border-slate-200 bg-white p-6">
        <h2 className="text-base font-semibold">Booking Assistant</h2>
        <p className="text-xs text-slate-500">
          Ask about policies or check live room availability and prepare a
          booking.
        </p>
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (!chatMsg.trim() || !slug) return;
            setError(null);
            setChatBusy(true);
            try {
              const res = await apiFetch<BookingAssistantResponse>(
                `/api/v1/public/${encodeURIComponent(slug)}/assistant/messages`,
                {
                  method: "POST",
                  body: JSON.stringify({
                    message: chatMsg.trim(),
                    conversation_id: chatConvId,
                  }),
                },
              );
              setChatConvId(res.conversation_id);
              setChatReply(res);
              setChatMsg("");
            } catch (err) {
              setError(
                err instanceof Error ? err.message : "Assistant request failed",
              );
            } finally {
              setChatBusy(false);
            }
          }}
          className="flex gap-2"
        >
          <input
            type="text"
            placeholder="e.g. Check availability from 2026-12-20 to 2026-12-22 for 2 guests"
            value={chatMsg}
            onChange={(e) => setChatMsg(e.target.value)}
            className="flex-1 rounded-md border border-slate-300 px-3 py-1.5 text-sm"
          />
          <button
            type="submit"
            disabled={chatBusy}
            className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            {chatBusy ? "Sending..." : "Ask"}
          </button>
        </form>
        {chatReply && (
          <div className="space-y-2 rounded border border-slate-200 bg-slate-50 p-3 text-sm">
            <p className="whitespace-pre-line">{chatReply.reply}</p>
            {chatReply.pending_actions.map((act) => (
              <button
                key={act.action_id}
                type="button"
                disabled={chatBusy}
                onClick={async () => {
                  setChatBusy(true);
                  setError(null);
                  try {
                    const res = await apiFetch<BookingAssistantResponse>(
                      `/api/v1/public/${encodeURIComponent(slug)}/assistant/messages`,
                      {
                        method: "POST",
                        body: JSON.stringify({
                          message: `Confirm ${act.action_id}`,
                          conversation_id: chatConvId,
                          confirm_action_id: act.action_id,
                        }),
                      },
                    );
                    setChatConvId(res.conversation_id);
                    setChatReply(res);
                  } catch (err) {
                    setError(
                      err instanceof Error
                        ? err.message
                        : "Reservation confirmation failed",
                    );
                  } finally {
                    setChatBusy(false);
                  }
                }}
                className="rounded bg-emerald-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-800 disabled:opacity-50"
              >
                Confirm: {act.summary}
              </button>
            ))}
          </div>
        )}
      </section>
    </main>
  );
}
