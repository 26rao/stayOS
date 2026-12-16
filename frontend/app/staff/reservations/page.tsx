"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";

import { AuthenticatedShell } from "@/components/shell/AuthenticatedShell";
import { IconCalendar, IconChevronLeft, IconChevronRight } from "@/components/ui/icons";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  Skeleton,
} from "@/components/ui/primitives";
import { apiFetch, getStoredToken } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { hotelDate, shiftDate } from "@/lib/hotelDate";
import { useMinuteClock } from "@/lib/useMinuteClock";
import { useRealtimeSync } from "@/lib/useRealtimeSync";

interface Reservation {
  id: string;
  booking_reference: string;
  guest_name: string;
  room_id: string;
  room_number: string;
  room_type_name: string;
  arrival_date: string;
  departure_date: string;
  guests_count: number;
  status: "confirmed" | "checked_in" | "checked_out" | "cancelled";
  nightly_rate_snapshot: number;
  nights: number;
  estimated_total_paise: number;
  stay_id: string | null;
}

interface IssuedCredential {
  room_number: string;
  credential: string;
  expires_at: string;
  access_url: string;
}

interface RoomQr {
  room_number: string;
  access_url: string;
  svg: string;
}

const CALENDAR_DAY = new Intl.DateTimeFormat("en-IN", { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" });

function reservationBadge(
  status: Reservation["status"],
): "gold" | "success" | "neutral" | "danger" {
  switch (status) {
    case "confirmed":
      return "gold";
    case "checked_in":
      return "success";
    case "cancelled":
      return "danger";
    case "checked_out":
      return "neutral";
  }
}

export default function StaffReservationsPage() {
  const { activeMembership, activeRole } = useAuth();
  const hotelId = activeMembership?.hotel_id ?? "";
  const hotelSlug = activeMembership?.hotel_slug;
  const now = useMinuteClock();
  const today = hotelDate(activeMembership?.hotel_timezone, new Date(now));

  const [reservations, setReservations] = useState<Reservation[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [issuedCredential, setIssuedCredential] =
    useState<IssuedCredential | null>(null);
  const [roomQr, setRoomQr] = useState<RoomQr | null>(null);
  const [calendarOffset, setCalendarOffset] = useState(0);
  const [calendar, setCalendar] = useState<{ key: string; items?: Reservation[] } | null>(null);
  const [selectedDay, setSelectedDay] = useState("");
  const [availability, setAvailability] = useState<{ day: string; count?: number; error?: string } | null>(null);
  const availabilityDay = selectedDay || today;
  const weekStart = shiftDate(today, calendarOffset);
  const weekEnd = shiftDate(weekStart, 7);
  const calendarKey = `${hotelId}:${weekStart}:${statusFilter}`;
  const calendarReservations = calendar?.key === calendarKey ? calendar.items : undefined;

  const canOperateFrontDesk =
    activeRole !== null &&
    ["owner", "manager", "reception"].includes(activeRole);

  const loadReservations = useCallback(
    async (targetHotelId: string, status: string) => {
      if (!targetHotelId) return;
      setError(null);
      try {
        const qs = new URLSearchParams({ limit: "100" });
        if (status) qs.set("status", status);
        if (selectedDay) {
          qs.set("from_date", shiftDate(selectedDay, -1));
          qs.set("to_date", shiftDate(selectedDay, 1));
        }
        const res = await apiFetch<{ items: Reservation[] }>(
          `/api/v1/hotels/${targetHotelId}/reservations?${qs.toString()}`,
        );
        setReservations(res.items);
      } catch (err) {
        setError(
          err instanceof Error ? err.message : "Failed to load reservations",
        );
      } finally {
        setLoading(false);
      }
    },
    [selectedDay],
  );

  useEffect(() => {
    if (!hotelId) {
      setLoading(false);
      return;
    }
    setLoading(true);
    void loadReservations(hotelId, statusFilter);
  }, [hotelId, loadReservations, statusFilter]);

  const syncReservations = useCallback(async () => {
    if (hotelId) {
      await loadReservations(hotelId, statusFilter);
    }
  }, [hotelId, loadReservations, statusFilter]);

  const loadCalendar = useCallback(async (signal?: AbortSignal) => {
    if (!hotelId) return;
    const query = new URLSearchParams({ from_date: shiftDate(weekStart, -1), to_date: weekEnd, limit: "100" });
    if (statusFilter) query.set("status", statusFilter);
    try {
      const result = await apiFetch<{ items: Reservation[] }>(`/api/v1/hotels/${hotelId}/reservations?${query}`, { signal });
      if (!signal?.aborted) setCalendar({ key: calendarKey, items: result.items });
    } catch (err) {
      if (!signal?.aborted) {
        setCalendar({ key: calendarKey });
        setError(err instanceof Error ? err.message : "Could not load the reservation calendar.");
      }
    }
  }, [calendarKey, hotelId, statusFilter, weekEnd, weekStart]);

  const loadAvailability = useCallback(async (signal?: AbortSignal) => {
    if (!hotelSlug || availabilityDay < today) return;
    const query = new URLSearchParams({ arrival: availabilityDay, departure: shiftDate(availabilityDay, 1), guests: "1" });
    try {
      const result = await apiFetch<{ available_rooms: unknown[] }>(
        `/api/v1/public/${encodeURIComponent(hotelSlug)}/availability?${query}`,
        { signal },
      );
      if (!signal?.aborted) setAvailability({ day: availabilityDay, count: result.available_rooms.length });
    } catch (err) {
      if (!signal?.aborted) setAvailability({ day: availabilityDay, error: err instanceof Error ? err.message : "Room availability is unavailable." });
    }
  }, [availabilityDay, hotelSlug, today]);

  useEffect(() => {
    const request = new AbortController();
    void loadCalendar(request.signal);
    return () => request.abort();
  }, [loadCalendar]);

  useEffect(() => {
    const request = new AbortController();
    void loadAvailability(request.signal);
    return () => request.abort();
  }, [loadAvailability]);

  const realtimeStatus = useRealtimeSync({
    path: hotelId ? `/api/v1/ws/hotels/${hotelId}` : null,
    token: getStoredToken(),
    enabled: Boolean(hotelId),
    onSync: async () => { await Promise.all([syncReservations(), loadCalendar(), loadAvailability()]); },
  });

  async function handleCancel(reservationId: string) {
    if (!hotelId) return;
    setError(null);
    try {
      const updated = await apiFetch<Reservation>(
        `/api/v1/hotels/${hotelId}/reservations/${reservationId}/cancel`,
        { method: "POST" },
      );
      setReservations((prev) =>
        prev.map((r) => (r.id === reservationId ? updated : r)),
      );
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not cancel reservation",
      );
    }
  }

  async function handleCheckIn(reservationId: string) {
    if (!hotelId) return;
    setError(null);
    try {
      const stay = await apiFetch<{ id: string }>(
        `/api/v1/hotels/${hotelId}/reservations/${reservationId}/check-in`,
        { method: "POST" },
      );
      setReservations((prev) =>
        prev.map((r) =>
          r.id === reservationId
            ? { ...r, status: "checked_in", stay_id: stay.id }
            : r,
        ),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Check-in failed");
    }
  }

  async function handleIssueCredential(stayId: string) {
    if (!hotelId) return;
    setError(null);
    try {
      const issued = await apiFetch<IssuedCredential>(
        `/api/v1/hotels/${hotelId}/stays/${stayId}/guest-session`,
        { method: "POST", body: JSON.stringify({ ttl_minutes: 60 }) },
      );
      setIssuedCredential(issued);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not issue guest credential",
      );
    }
  }

  async function handleViewQr(roomId: string) {
    if (!hotelId) return;
    setError(null);
    try {
      const qr = await apiFetch<RoomQr>(
        `/api/v1/hotels/${hotelId}/rooms/${roomId}/qr`,
      );
      setRoomQr(qr);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load room QR");
    }
  }

  const counts = useMemo(
    () => ({
      confirmed: reservations.filter((r) => r.status === "confirmed").length,
      checkedIn: reservations.filter((r) => r.status === "checked_in").length,
      checkedOut: reservations.filter((r) => r.status === "checked_out").length,
    }),
    [reservations],
  );

  const visibleReservations = reservations.filter((r) => {
    if (selectedDay && (r.arrival_date > selectedDay || r.departure_date < selectedDay)) return false;
    const q = search.trim().toLowerCase();
    if (!q) return true;
    return (
      r.guest_name.toLowerCase().includes(q) ||
      r.booking_reference.toLowerCase().includes(q) ||
      r.room_number.toLowerCase().includes(q)
    );
  });
  const days = Array.from({ length: 7 }, (_, index) => shiftDate(weekStart, index));

  return (
    <AuthenticatedShell
      title="Reservations & Front Desk"
      subtitle="Check-in queue, guest QR credentials, room assignments, and folio settlement."
      allowedRoles={["owner", "manager", "reception"]}
      actions={
        realtimeStatus !== "idle" ? (
          <Badge variant={realtimeStatus === "live" ? "success" : "neutral"}>
            Sync: {realtimeStatus}
          </Badge>
        ) : undefined
      }
    >
      <div className="space-y-5">
        {error && (
          <ErrorBanner
            message={error}
            onRetry={() => void loadReservations(hotelId, statusFilter)}
          />
        )}

        {issuedCredential && (
          <Card className="border-emerald-200 bg-emerald-50 p-5 text-sm text-emerald-950">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <Badge variant="success">One-Time Guest Key Issued</Badge>
                <h2 className="mt-2 font-semibold">
                  Room {issuedCredential.room_number} Credential
                </h2>
                <p className="mt-1">
                  Code:{" "}
                  <code className="rounded bg-white px-2 py-0.5 font-mono font-semibold text-forest">
                    {issuedCredential.credential}
                  </code>
                </p>
                <p className="mt-1.5 text-xs text-emerald-800">
                  Portal URL:{" "}
                  <Link href={issuedCredential.access_url} className="underline">
                    {issuedCredential.access_url}
                  </Link>
                </p>
              </div>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                onClick={() => setIssuedCredential(null)}
              >
                Dismiss
              </Button>
            </div>
          </Card>
        )}

        {roomQr && (
          <Card className="flex flex-wrap items-center justify-between gap-4 p-5 text-sm">
            <div>
              <h2 className="font-semibold text-ink">
                Static Room QR — Room {roomQr.room_number}
              </h2>
              <p className="mt-1 text-xs text-ink-muted">
                Points to{" "}
                <span className="font-mono text-ink">{roomQr.access_url}</span>.
                Guests also enter the check-in stay credential above.
              </p>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                className="mt-3"
                onClick={() => setRoomQr(null)}
              >
                Close QR
              </Button>
            </div>
            <img
              src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(roomQr.svg)}`}
              alt={`QR code for room ${roomQr.room_number}`}
              className="h-32 w-32 rounded-lg border border-border-warm bg-white p-1.5"
            />
          </Card>
        )}

        {/* Shift Summary Strip */}
        <section className="grid grid-cols-3 gap-3">
          <Card className="p-4">
            <p className="text-xs text-ink-muted">Confirmed Arrivals</p>
            <p className="mt-1 text-xl font-semibold text-ink">
              {counts.confirmed}
            </p>
          </Card>
          <Card className="p-4">
            <p className="text-xs text-ink-muted">In-House Stays</p>
            <p className="mt-1 text-xl font-semibold text-emerald-800">
              {counts.checkedIn}
            </p>
          </Card>
          <Card className="p-4">
            <p className="text-xs text-ink-muted">Checked Out</p>
            <p className="mt-1 text-xl font-semibold text-ink-muted">
              {counts.checkedOut}
            </p>
          </Card>
        </section>

        <Card className="p-4 sm:p-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="font-semibold">Reservation calendar</h2>
              <p className="mt-1 text-xs text-ink-muted">Arrivals and departures for the current status filter</p>
            </div>
            <div className="flex gap-1">
              <Button type="button" size="sm" variant="secondary" aria-label="Previous seven days" onClick={() => setCalendarOffset((value) => value - 7)}><IconChevronLeft /></Button>
              <Button type="button" size="sm" variant="secondary" onClick={() => { setCalendarOffset(0); setSelectedDay(""); }}>Today</Button>
              <Button type="button" size="sm" variant="secondary" aria-label="Next seven days" onClick={() => setCalendarOffset((value) => value + 7)}><IconChevronRight /></Button>
            </div>
          </div>
          <div className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4 xl:grid-cols-7" role="group" aria-label="Select a reservation date">
            {days.map((day) => {
              const inCount = calendarReservations?.filter((reservation) => reservation.arrival_date === day && reservation.status !== "cancelled").length;
              const outCount = calendarReservations?.filter((reservation) => reservation.departure_date === day && reservation.status !== "cancelled").length;
              return <button key={day} type="button" aria-pressed={selectedDay === day} onClick={() => setSelectedDay(selectedDay === day ? "" : day)}
                className="rounded-control border border-border-warm px-2 py-2 text-left hover:border-forest/45 aria-pressed:border-forest aria-pressed:bg-forest-soft"
              >
                <span className="block text-xs font-semibold">{CALENDAR_DAY.format(new Date(day))}</span>
                <span className="mt-1 block text-xs text-ink-muted">{inCount === undefined ? "—" : `${inCount} in · ${outCount} out`}</span>
              </button>;
            })}
          </div>
          {availabilityDay >= today ? <div className="mt-3 text-sm">
            {availability?.day !== availabilityDay ? <p role="status" className="text-ink-muted">Checking room availability…</p> : availability.error ? (
              <ErrorBanner message={availability.error} onRetry={() => void loadAvailability()} />
            ) : <p role="status"><strong>{availability.count}</strong> rooms available for an overnight stay on <time dateTime={availabilityDay}>{CALENDAR_DAY.format(new Date(availabilityDay))}</time></p>}
          </div> : null}
        </Card>

        {/* Status Tabs & Search */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap gap-1.5">
            {[
              { value: "", label: "All" },
              { value: "confirmed", label: "Confirmed" },
              { value: "checked_in", label: "Checked In" },
              { value: "checked_out", label: "Checked Out" },
              { value: "cancelled", label: "Cancelled" },
            ].map((tab) => (
              <button
                key={tab.label}
                type="button"
                aria-pressed={statusFilter === tab.value}
                onClick={() => {
                  setStatusFilter(tab.value);
                  setIssuedCredential(null);
                  setRoomQr(null);
                }}
                className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer ${
                  statusFilter === tab.value
                    ? "bg-forest text-white"
                    : "border border-border-warm bg-surface text-ink-muted hover:text-ink"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>

          <input
            type="search"
            aria-label="Find a reservation"
            placeholder="Search guest, ref, or room..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="h-9 w-full rounded-lg border border-border-warm bg-surface px-3 text-xs sm:w-64"
          />
        </div>

        {loading ? (
          <Skeleton className="h-64 w-full" />
        ) : visibleReservations.length === 0 ? (
          <EmptyState
            icon={<IconCalendar className="h-5 w-5" />}
            title="No reservations match your filter"
            description="Adjust the status filter or search query to inspect other bookings."
          />
        ) : (
          <Card className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-border-warm bg-ivory/70 text-xs uppercase text-ink-muted">
                <tr>
                  <th className="px-4 py-3">Ref</th>
                  <th className="px-4 py-3">Guest</th>
                  <th className="px-4 py-3">Room</th>
                  <th className="px-4 py-3">Stay Window</th>
                  <th className="px-4 py-3">Total</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border-warm">
                {visibleReservations.map((r) => (
                  <tr key={r.id} className="hover:bg-ivory/40">
                    <td className="px-4 py-3 font-mono text-xs font-medium text-ink">
                      {r.booking_reference}
                    </td>
                    <td className="px-4 py-3 font-medium text-ink">
                      {r.guest_name}{" "}
                      <span className="text-xs font-normal text-ink-muted">
                        ({r.guests_count})
                      </span>
                    </td>
                    <td className="px-4 py-3 text-ink-muted">
                      {r.room_number} · {r.room_type_name}
                    </td>
                    <td className="px-4 py-3 text-xs text-ink-muted">
                      {r.arrival_date} → {r.departure_date}
                    </td>
                    <td className="px-4 py-3 font-medium text-ink">
                      ₹{(r.estimated_total_paise / 100).toFixed(0)}
                    </td>
                    <td className="px-4 py-3">
                      <Badge variant={reservationBadge(r.status)}>
                        {r.status}
                      </Badge>
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap gap-1.5">
                        {canOperateFrontDesk && r.status === "confirmed" && (
                          <>
                            <Button
                              type="button"
                              size="sm"
                              onClick={() => handleCheckIn(r.id)}
                            >
                              Check in
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              variant="secondary"
                              onClick={() => handleCancel(r.id)}
                              className="text-red-700 hover:bg-red-50"
                            >
                              Cancel
                            </Button>
                          </>
                        )}
                        {canOperateFrontDesk &&
                          r.status === "checked_in" &&
                          r.stay_id && (
                            <>
                              <Button
                                type="button"
                                size="sm"
                                variant="secondary"
                                onClick={() =>
                                  handleIssueCredential(r.stay_id as string)
                                }
                              >
                                Guest Key
                              </Button>
                              <Button
                                type="button"
                                size="sm"
                                variant="secondary"
                                onClick={() => handleViewQr(r.room_id)}
                              >
                                Room QR
                              </Button>
                              <Link
                                href={`/staff/billing/${r.stay_id}?hotel=${encodeURIComponent(hotelId)}`}
                                className="inline-flex h-8 items-center rounded-lg bg-forest px-3 text-xs font-medium text-white hover:bg-forest-hover"
                              >
                                Billing &amp; Checkout
                              </Link>
                            </>
                          )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        )}
      </div>
    </AuthenticatedShell>
  );
}
