"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { AuthenticatedShell } from "@/components/shell/AuthenticatedShell";
import { IconCalendar } from "@/components/ui/icons";
import { GuestAccessPanel, type IssuedCredential, type RoomQr } from "@/components/reception/GuestAccessPanel";
import { ReservationTimeline, eligibilityLabels, type DeskReservation as Reservation, type DeskRoom } from "@/components/reception/ReservationTimeline";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  Skeleton,
} from "@/components/ui/primitives";
import { ApiError, apiFetch, getStoredToken } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { hotelDate, shiftDate } from "@/lib/hotelDate";
import { hotelDisplayName } from "@/lib/hotelDisplayName";
import { useMinuteClock } from "@/lib/useMinuteClock";
import { useRealtimeSync } from "@/lib/useRealtimeSync";

interface GuestAccess {
  hotelId: string;
  stayId: string;
  roomId: string;
  roomNumber: string;
  bookingReference: string;
  qr?: RoomQr;
  credential?: IssuedCredential;
  busy: boolean;
  error?: string;
}

async function pagedItems<T>(path: string, query: URLSearchParams, signal?: AbortSignal): Promise<T[]> {
  const items: T[] = [];
  query.set("limit", "100");
  do {
    query.set("offset", String(items.length));
    const result = await apiFetch<{ items: T[]; total: number }>(path + "?" + query, { signal });
    items.push(...result.items);
    if (result.items.length < 100 || items.length >= result.total) return items;
  } while (!signal?.aborted);
  return items;
}

function checkInMessage(error: unknown) {
  if (!(error instanceof ApiError)) return error instanceof Error ? error.message : "Check-in failed.";
  const resolution: Record<string, string> = {
    room_not_ready: "Ask housekeeping or maintenance to release the room, then refresh its readiness.",
    invalid_check_in_date: "Check the arrival and departure dates in the hotel's local time.",
    room_occupied: "Complete the prior checkout and cleaning before trying again.",
    invalid_transition: "Refresh the reservation and use its current status.",
  };
  return [error.message, resolution[error.code], error.requestId ? "Request ID " + error.requestId : null].filter(Boolean).join(" ");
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
  const { activeMembership } = useAuth();
  const hotelId = activeMembership?.hotel_id ?? "";
  const hotelSlug = activeMembership?.hotel_slug;
  const now = useMinuteClock();
  const today = hotelDate(activeMembership?.hotel_timezone, new Date(now));

  const [desk, setDesk] = useState<{ hotelId: string; items: Reservation[] } | null>(null);
  const [statusFilter, setStatusFilter] = useState("");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [guestAccess, setGuestAccess] = useState<GuestAccess | null>(null);
  const accessRequest = useRef(0);
  const issuingAccess = useRef(new Set<string>());
  const [actionInProgress, setActionInProgress] = useState<string | null>(null);
  const [inspection, setInspection] = useState<{ hotelId: string; reservation: Reservation } | null>(null);
  const inspectionHeading = useRef<HTMLHeadingElement>(null);
  const [calendarOffset, setCalendarOffset] = useState(0);
  const [calendar, setCalendar] = useState<{ key: string; rooms?: DeskRoom[]; items?: Reservation[]; error?: string } | null>(null);
  const [selectedDay, setSelectedDay] = useState("");
  const [availability, setAvailability] = useState<{ day: string; count?: number; error?: string } | null>(null);
  const availabilityDay = selectedDay || today;
  const weekStart = shiftDate(today, calendarOffset);
  const weekEnd = shiftDate(weekStart, 7);
  const reservations = useMemo(() => desk?.hotelId === hotelId ? desk.items : [], [desk, hotelId]);
  const calendarKey = hotelId + ":" + weekStart;
  const currentCalendar = calendar?.key === calendarKey ? calendar : null;
  const visibleAccess = guestAccess?.hotelId === hotelId ? guestAccess : null;
  const inspected = inspection?.hotelId === hotelId ? inspection.reservation : null;

  const loadReservations = useCallback(
    async (targetHotelId: string, status: string, signal?: AbortSignal) => {
      if (!targetHotelId) return;
      setError(null);
      try {
        const qs = new URLSearchParams({ limit: "100" });
        if (status) qs.set("status", status);
        if (selectedDay) {
          qs.set("from_date", shiftDate(selectedDay, -1));
          qs.set("to_date", shiftDate(selectedDay, 1));
        }
        const items = await pagedItems<Reservation>("/api/v1/hotels/" + targetHotelId + "/reservations", qs, signal);
        if (!signal?.aborted) setDesk({ hotelId: targetHotelId, items });
      } catch (err) {
        if (signal?.aborted) return;
        setError(
          err instanceof Error ? err.message : "Failed to load reservations",
        );
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [selectedDay],
  );

  useEffect(() => {
    if (!hotelId) {
      setLoading(false);
      return;
    }
    const request = new AbortController();
    setLoading(true);
    void loadReservations(hotelId, statusFilter, request.signal);
    return () => request.abort();
  }, [hotelId, loadReservations, statusFilter]);

  const syncReservations = useCallback(async () => {
    if (hotelId) {
      await loadReservations(hotelId, statusFilter);
    }
  }, [hotelId, loadReservations, statusFilter]);

  const loadCalendar = useCallback(async (signal?: AbortSignal) => {
    if (!hotelId) return;
    const base = "/api/v1/hotels/" + hotelId;
    const query = new URLSearchParams({ from_date: shiftDate(weekStart, -1), to_date: weekEnd });
    try {
      const [items, rooms] = await Promise.all([
        pagedItems<Reservation>(base + "/reservations", query, signal),
        pagedItems<DeskRoom>(base + "/rooms", new URLSearchParams(), signal),
      ]);
      if (!signal?.aborted) setCalendar({ key: calendarKey, items, rooms });
    } catch (err) {
      if (!signal?.aborted) {
        setCalendar({ key: calendarKey, error: err instanceof Error ? err.message : "Could not load the reservation calendar." });
      }
    }
  }, [calendarKey, hotelId, weekEnd, weekStart]);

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

  function inspectReservation(reservation: Reservation) {
    setInspection({ hotelId, reservation });
    requestAnimationFrame(() => inspectionHeading.current?.focus());
  }

  function closeGuestAccess() {
    accessRequest.current += 1;
    setGuestAccess(null);
  }

  async function loadGuestAccess(access: GuestAccess, options: { qr?: boolean; issue?: boolean }) {
    if (options.issue && issuingAccess.current.has(access.stayId)) return;
    if (options.issue) issuingAccess.current.add(access.stayId);
    const version = ++accessRequest.current;
    const priorCredential = options.issue ? undefined : access.credential;
    setGuestAccess({ ...access, credential: priorCredential, busy: true, error: undefined });
    const base = "/api/v1/hotels/" + access.hotelId;
    const [qr, credential] = await Promise.allSettled([
      options.qr ? apiFetch<RoomQr>(base + "/rooms/" + access.roomId + "/qr", { signal: AbortSignal.timeout(15_000) }) : access.qr,
      options.issue ? apiFetch<IssuedCredential>(base + "/stays/" + access.stayId + "/guest-session", {
        method: "POST", body: JSON.stringify({ ttl_minutes: 60 }), signal: AbortSignal.timeout(15_000),
      }) : priorCredential,
    ]);
    if (options.issue) issuingAccess.current.delete(access.stayId);
    if (version !== accessRequest.current) return;
    setGuestAccess({
      ...access, busy: false,
      qr: qr.status === "fulfilled" ? qr.value : access.qr,
      credential: credential.status === "fulfilled" ? credential.value : undefined,
      error: [qr, credential].flatMap((result, index) => result.status === "rejected" ? [
        index === 0 ? "Could not load the room QR. Use Load room QR to retry." : "Could not issue an access code.",
        result.reason instanceof Error ? result.reason.message : null,
        result.reason instanceof ApiError && result.reason.requestId ? "Support reference: " + result.reason.requestId : null,
      ].filter(Boolean) : [])
        .concat(options.issue && credential.status === "rejected" ? ["Issue a fresh code before handing one to the guest."] : [])
        .join(" "),
    });
  }

  function openGuestAccess(reservation: Reservation, stayId: string, issue = false) {
    return loadGuestAccess({
      hotelId, stayId, roomId: reservation.room_id, roomNumber: reservation.room_number,
      bookingReference: reservation.booking_reference, busy: false,
    }, { qr: true, issue });
  }

  async function handleCancel(reservationId: string) {
    if (!hotelId || actionInProgress) return;
    setActionError(null);
    setActionInProgress(reservationId);
    try {
      await apiFetch<Reservation>(
        "/api/v1/hotels/" + hotelId + "/reservations/" + reservationId + "/cancel",
        { method: "POST" },
      );
      setInspection(null);
      await Promise.all([syncReservations(), loadCalendar(), loadAvailability()]);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not cancel reservation");
    } finally {
      setActionInProgress(null);
    }
  }

  async function handleCheckIn(reservation: Reservation) {
    if (!hotelId || actionInProgress) return;
    setActionError(null);
    setActionInProgress(reservation.id);
    try {
      const stay = await apiFetch<{ id: string }>(
        "/api/v1/hotels/" + hotelId + "/reservations/" + reservation.id + "/check-in",
        { method: "POST" },
      );
      setInspection(null);
      await Promise.all([openGuestAccess(reservation, stay.id, true), syncReservations(), loadCalendar()]);
    } catch (err) {
      await Promise.all([syncReservations(), loadCalendar()]);
      setActionError(checkInMessage(err));
    } finally {
      setActionInProgress(null);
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
      r.group_booking_reference?.toLowerCase().includes(q) ||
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
        {actionError && <ErrorBanner message={actionError} />}

        {visibleAccess && (
          <GuestAccessPanel
            hotelName={hotelDisplayName(activeMembership?.hotel_name ?? "StayOS")}
            key={visibleAccess.stayId}
            room={visibleAccess.roomNumber}
            now={now}
            timeZone={activeMembership?.hotel_timezone}
            {...visibleAccess}
            onIssue={() => void loadGuestAccess(visibleAccess, { issue: true })}
            onLoadQr={() => void loadGuestAccess(visibleAccess, { qr: true })}
            onClose={closeGuestAccess}
          />
        )}

        {inspected && (
          <Card className="flex flex-wrap items-start justify-between gap-3 p-4">
            <div>
              <h2 ref={inspectionHeading} tabIndex={-1} className="font-semibold text-ink">{inspected.booking_reference} · Room {inspected.room_number}</h2>
              {inspected.group_booking_reference && <p className="mt-1 text-xs text-ink-muted">Group reference {inspected.group_booking_reference}</p>}
              <p className="mt-1 text-sm text-ink">{inspected.guest_name} · {inspected.guests_count} guests</p>
              <p className="mt-1 text-sm text-ink-muted">{inspected.arrival_date} to {inspected.departure_date} · ₹{(inspected.estimated_total_paise / 100).toLocaleString("en-IN")}</p>
              <p className="mt-1 text-xs text-ink-muted">{inspected.check_in_eligibility ? eligibilityLabels[inspected.check_in_eligibility] : inspected.status.replaceAll("_", " ")}</p>
            </div>
            <Button type="button" size="sm" variant="secondary" onClick={() => setInspection(null)}>Close details</Button>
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

        <ReservationTimeline
          key={hotelId}
          rooms={currentCalendar?.rooms ?? []}
          reservations={currentCalendar?.items}
          days={days}
          today={today}
          selectedDay={selectedDay}
          error={currentCalendar?.error}
          onNavigate={(offset) => {
            setCalendarOffset((value) => value + offset);
            setSelectedDay("");
            setInspection(null);
          }}
          onToday={() => { setCalendarOffset(0); setSelectedDay(""); setInspection(null); }}
          onDate={(day) => setSelectedDay(selectedDay === day ? "" : day)}
          onInspect={inspectReservation}
          onRetry={() => void loadCalendar()}
        />
        {availabilityDay >= today && (
          <div className="text-sm">
            {availability?.day !== availabilityDay ? <p role="status" className="text-ink-muted">Checking room availability…</p> : availability.error ? (
              <ErrorBanner message={availability.error} onRetry={() => void loadAvailability()} />
            ) : <p role="status"><strong>{availability.count}</strong> rooms available for an overnight stay on <time dateTime={availabilityDay}>{CALENDAR_DAY.format(new Date(availabilityDay))}</time></p>}
          </div>
        )}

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
                  setInspection(null);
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
                      {r.group_booking_reference && <span className="mt-1 block text-ink-muted">{r.group_booking_reference}</span>}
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
                        {r.status.replaceAll("_", " ")}
                      </Badge>
                      {r.check_in_eligibility && r.status !== "cancelled" && r.status !== "checked_out" && (
                        <span className="mt-1 block text-xs text-ink-muted">{eligibilityLabels[r.check_in_eligibility]}</span>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex flex-wrap gap-1.5">
                        {r.status === "confirmed" && (
                          <>
                            <Button
                              type="button"
                              size="sm"
                              disabled={Boolean(actionInProgress) || r.check_in_eligibility !== "ready"}
                              onClick={() => void handleCheckIn(r)}
                            >
                              Check in
                            </Button>
                            <Button
                              type="button"
                              size="sm"
                              variant="secondary"
                              disabled={Boolean(actionInProgress)}
                              onClick={() => void handleCancel(r.id)}
                              className="text-red-700 hover:bg-red-50"
                            >
                              Cancel
                            </Button>
                          </>
                        )}
                        {r.status === "checked_in" &&
                          r.stay_id && (
                            <>
                              <Button
                                type="button"
                                size="sm"
                                variant="secondary"
                                onClick={() => { if (r.stay_id) void openGuestAccess(r, r.stay_id); }}
                              >
                                Guest access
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
