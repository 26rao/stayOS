"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import {
  ApiError,
  apiFetch,
  clearStoredToken,
  getStoredToken,
} from "@/lib/api";
import { useRealtimeSync } from "@/lib/useRealtimeSync";

interface Hotel {
  id: string;
  name: string;
  role: string;
}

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

export default function StaffReservationsPage() {
  const router = useRouter();
  const [hotels, setHotels] = useState<Hotel[]>([]);
  const [selectedHotelId, setSelectedHotelId] = useState("");
  const [reservations, setReservations] = useState<Reservation[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [issuedCredential, setIssuedCredential] =
    useState<IssuedCredential | null>(null);
  const [roomQr, setRoomQr] = useState<RoomQr | null>(null);

  const selectedHotel = hotels.find((h) => h.id === selectedHotelId) ?? null;
  const canOperateFrontDesk = ["owner", "reception"].includes(
    selectedHotel?.role ?? "",
  );

  const loadReservations = useCallback(
    async (hotelId: string, status: string) => {
      const qs = new URLSearchParams({ limit: "100" });
      if (status) qs.set("status", status);
      const res = await apiFetch<{ items: Reservation[] }>(
        `/api/v1/hotels/${hotelId}/reservations?${qs.toString()}`,
      );
      setReservations(res.items);
    },
    [],
  );

  const syncReservations = useCallback(async () => {
    if (selectedHotelId) {
      await loadReservations(selectedHotelId, statusFilter);
    }
  }, [loadReservations, selectedHotelId, statusFilter]);

  const realtimeStatus = useRealtimeSync({
    path: selectedHotelId ? `/api/v1/ws/hotels/${selectedHotelId}` : null,
    token: getStoredToken(),
    enabled: Boolean(selectedHotelId),
    onSync: syncReservations,
  });

  useEffect(() => {
    if (!getStoredToken()) {
      router.replace("/login");
      return;
    }

    let cancelled = false;
    async function init() {
      setLoading(true);
      setError(null);
      try {
        const res = await apiFetch<{ items: Hotel[] }>("/api/v1/hotels?limit=50");
        if (cancelled) return;
        setHotels(res.items);
        if (res.items.length > 0) {
          const firstId = res.items[0].id;
          setSelectedHotelId(firstId);
          await loadReservations(firstId, "");
        }
      } catch (err) {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 401) {
          clearStoredToken();
          router.replace("/login");
          return;
        }
        setError(
          err instanceof Error ? err.message : "Failed to load reservations",
        );
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    init();
    return () => {
      cancelled = true;
    };
  }, [loadReservations, router]);

  async function handleFilterChange(hotelId: string, status: string) {
    setSelectedHotelId(hotelId);
    setStatusFilter(status);
    setIssuedCredential(null);
    setRoomQr(null);
    setLoading(true);
    setError(null);
    try {
      await loadReservations(hotelId, status);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load reservations",
      );
    } finally {
      setLoading(false);
    }
  }

  async function handleCancel(reservationId: string) {
    if (!selectedHotelId) return;
    setError(null);
    try {
      const updated = await apiFetch<Reservation>(
        `/api/v1/hotels/${selectedHotelId}/reservations/${reservationId}/cancel`,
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
    if (!selectedHotelId) return;
    setError(null);
    try {
      const stay = await apiFetch<{ id: string }>(
        `/api/v1/hotels/${selectedHotelId}/reservations/${reservationId}/check-in`,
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
    if (!selectedHotelId) return;
    setError(null);
    try {
      const issued = await apiFetch<IssuedCredential>(
        `/api/v1/hotels/${selectedHotelId}/stays/${stayId}/guest-session`,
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
    if (!selectedHotelId) return;
    setError(null);
    try {
      const qr = await apiFetch<RoomQr>(
        `/api/v1/hotels/${selectedHotelId}/rooms/${roomId}/qr`,
      );
      setRoomQr(qr);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load room QR");
    }
  }

  return (
    <main className="mx-auto max-w-5xl px-6 py-10">
      <header className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-200 pb-4">
        <div>
          <Link
            href="/"
            className="text-xs font-medium uppercase tracking-wider text-slate-500"
          >
            StayOS
          </Link>
          <h1 className="text-2xl font-semibold tracking-tight">
            Reception Reservations &amp; Check-In
          </h1>
          {realtimeStatus !== "idle" && (
            <p className="text-xs text-slate-500">Sync: {realtimeStatus}</p>
          )}
        </div>
        <div className="flex gap-2">
          <Link
            href="/owner/rooms"
            className="rounded-md border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-100"
          >
            Rooms
          </Link>
        </div>
      </header>

      {error && (
        <p
          role="alert"
          className="mt-4 rounded-md bg-red-50 px-4 py-2.5 text-sm text-red-700"
        >
          {error}
        </p>
      )}

      {issuedCredential && (
        <section className="mt-4 rounded-lg border border-emerald-200 bg-emerald-50 p-4 text-sm text-emerald-950">
          <div className="flex items-start justify-between gap-4">
            <div>
              <h2 className="font-semibold">
                One-Time Guest Credential (Room {issuedCredential.room_number})
              </h2>
              <p className="mt-1">
                Credential:{" "}
                <code className="rounded bg-white px-2 py-0.5 font-mono font-semibold">
                  {issuedCredential.credential}
                </code>
              </p>
              <p className="mt-1 text-xs text-emerald-800">
                Access URL: {issuedCredential.access_url} · Expires:{" "}
                {issuedCredential.expires_at}
              </p>
            </div>
            <button
              type="button"
              onClick={() => setIssuedCredential(null)}
              className="text-xs font-medium underline"
            >
              Dismiss
            </button>
          </div>
        </section>
      )}

      {roomQr && (
        <section className="mt-4 flex flex-wrap items-center justify-between gap-4 rounded-lg border border-slate-200 bg-white p-4 text-sm">
          <div>
            <h2 className="font-semibold">
              Static Room QR — Room {roomQr.room_number}
            </h2>
            <p className="mt-1 text-xs text-slate-600">
              Identifies room only ({roomQr.access_url}); requires separate stay
              credential.
            </p>
            <button
              type="button"
              onClick={() => setRoomQr(null)}
              className="mt-2 text-xs font-medium text-slate-600 underline"
            >
              Close QR
            </button>
          </div>
          <img
            src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(roomQr.svg)}`}
            alt={`QR code for room ${roomQr.room_number}`}
            className="h-32 w-32 rounded border border-slate-200 p-1"
          />
        </section>
      )}

      {loading ? (
        <p className="mt-8 text-sm text-slate-500">Loading reservations...</p>
      ) : hotels.length === 0 ? (
        <p className="mt-8 rounded-lg border border-slate-200 bg-white p-6 text-sm text-slate-600">
          No active hotel memberships found.
        </p>
      ) : (
        <div className="mt-6 space-y-4">
          <div className="flex flex-wrap items-center gap-3">
            <select
              aria-label="Property"
              value={selectedHotelId}
              onChange={(e) => handleFilterChange(e.target.value, statusFilter)}
              className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
            >
              {hotels.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.name} ({h.role})
                </option>
              ))}
            </select>

            <select
              aria-label="Status filter"
              value={statusFilter}
              onChange={(e) =>
                handleFilterChange(selectedHotelId, e.target.value)
              }
              className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
            >
              <option value="">All statuses</option>
              <option value="confirmed">confirmed</option>
              <option value="checked_in">checked_in</option>
              <option value="checked_out">checked_out</option>
              <option value="cancelled">cancelled</option>
            </select>
          </div>

          {reservations.length === 0 ? (
            <p className="rounded-lg border border-slate-200 bg-white p-6 text-sm text-slate-600">
              No reservations match the current filter.
            </p>
          ) : (
            <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 bg-slate-50 text-xs uppercase text-slate-500">
                  <tr>
                    <th className="px-4 py-3">Ref</th>
                    <th className="px-4 py-3">Guest</th>
                    <th className="px-4 py-3">Room</th>
                    <th className="px-4 py-3">Dates</th>
                    <th className="px-4 py-3">Total</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200">
                  {reservations.map((r) => (
                    <tr key={r.id}>
                      <td className="px-4 py-3 font-mono text-xs">
                        {r.booking_reference}
                      </td>
                      <td className="px-4 py-3">
                        {r.guest_name} ({r.guests_count})
                      </td>
                      <td className="px-4 py-3">
                        {r.room_number} · {r.room_type_name}
                      </td>
                      <td className="px-4 py-3">
                        {r.arrival_date} → {r.departure_date}
                      </td>
                      <td className="px-4 py-3">
                        ₹{(r.estimated_total_paise / 100).toFixed(0)}
                      </td>
                      <td className="px-4 py-3">{r.status}</td>
                      <td className="px-4 py-3">
                        <div className="flex flex-wrap gap-2">
                          {r.status === "confirmed" && canOperateFrontDesk && (
                            <>
                              <button
                                type="button"
                                onClick={() => handleCheckIn(r.id)}
                                className="rounded bg-slate-900 px-2.5 py-1 text-xs font-medium text-white hover:bg-slate-800"
                              >
                                Check in
                              </button>
                              <button
                                type="button"
                                onClick={() => handleCancel(r.id)}
                                className="rounded border border-red-300 px-2.5 py-1 text-xs font-medium text-red-700 hover:bg-red-50"
                              >
                                Cancel
                              </button>
                            </>
                          )}
                          {r.status === "checked_in" &&
                            r.stay_id &&
                            canOperateFrontDesk && (
                              <>
                                <button
                                  type="button"
                                  onClick={() =>
                                    handleIssueCredential(r.stay_id!)
                                  }
                                  className="rounded border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-800 hover:bg-slate-100"
                                >
                                  Guest key
                                </button>
                                <button
                                  type="button"
                                  onClick={() => handleViewQr(r.room_id)}
                                  className="rounded border border-slate-300 px-2.5 py-1 text-xs font-medium text-slate-800 hover:bg-slate-100"
                                >
                                  Room QR
                                </button>
                                <Link
                                  href={`/staff/billing/${r.stay_id}?hotel=${encodeURIComponent(selectedHotelId)}`}
                                  className="rounded bg-slate-900 px-2.5 py-1 text-xs font-medium text-white hover:bg-slate-800"
                                >
                                  Billing &amp; Checkout
                                </Link>
                              </>
                            )}
                          {!canOperateFrontDesk && (
                            <span className="text-xs text-slate-400">—</span>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </main>
  );
}
