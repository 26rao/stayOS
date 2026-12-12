"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useCallback, useEffect, useState } from "react";

import {
  ApiError,
  apiFetch,
  clearStoredToken,
  getStoredToken,
} from "@/lib/api";

type RoomStatus = "ready" | "dirty" | "out_of_service";

interface Hotel {
  id: string;
  name: string;
  slug: string;
  role: string;
  currency: string;
}

interface RoomType {
  id: string;
  name: string;
  capacity: number;
  nightly_rate_paise: number;
}

interface Room {
  id: string;
  hotel_id: string;
  type_id: string;
  room_type_name: string;
  capacity: number;
  nightly_rate_paise: number;
  number: string;
  operational_status: RoomStatus;
}

export default function OwnerRoomsPage() {
  const router = useRouter();
  const [hotels, setHotels] = useState<Hotel[]>([]);
  const [selectedHotelId, setSelectedHotelId] = useState<string>("");
  const [roomTypes, setRoomTypes] = useState<RoomType[]>([]);
  const [rooms, setRooms] = useState<Room[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [newNumber, setNewNumber] = useState("");
  const [newTypeId, setNewTypeId] = useState("");
  const [newStatus, setNewStatus] = useState<RoomStatus>("ready");
  const [submitting, setSubmitting] = useState(false);

  const selectedHotel = hotels.find((h) => h.id === selectedHotelId) ?? null;

  const loadHotelData = useCallback(async (hotelId: string) => {
    const [rtRes, roomsRes] = await Promise.all([
      apiFetch<{ items: RoomType[] }>(
        `/api/v1/hotels/${hotelId}/room-types?limit=100`,
      ),
      apiFetch<{ items: Room[] }>(`/api/v1/hotels/${hotelId}/rooms?limit=100`),
    ]);
    setRoomTypes(rtRes.items);
    setRooms(roomsRes.items);
    if (rtRes.items.length > 0) {
      setNewTypeId((prev) => prev || rtRes.items[0].id);
    }
  }, []);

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
          await loadHotelData(firstId);
        }
      } catch (err) {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 401) {
          clearStoredToken();
          router.replace("/login");
          return;
        }
        setError(err instanceof Error ? err.message : "Failed to load hotels");
      } finally {
        if (!cancelled) setLoading(false);
      }
    }

    init();
    return () => {
      cancelled = true;
    };
  }, [loadHotelData, router]);

  async function handleHotelChange(hotelId: string) {
    setSelectedHotelId(hotelId);
    setNewTypeId("");
    setError(null);
    setLoading(true);
    try {
      await loadHotelData(hotelId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load rooms");
    } finally {
      setLoading(false);
    }
  }

  async function handleCreateRoom(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!selectedHotelId || !newTypeId) return;
    setSubmitting(true);
    setError(null);
    try {
      const created = await apiFetch<Room>(
        `/api/v1/hotels/${selectedHotelId}/rooms`,
        {
          method: "POST",
          body: JSON.stringify({
            type_id: newTypeId,
            number: newNumber.trim(),
            operational_status: newStatus,
          }),
        },
      );
      setRooms((prev) =>
        [...prev, created].sort((a, b) => a.number.localeCompare(b.number)),
      );
      setNewNumber("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create room");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleStatusChange(roomId: string, status: RoomStatus) {
    if (!selectedHotelId) return;
    setError(null);
    try {
      const updated = await apiFetch<Room>(
        `/api/v1/hotels/${selectedHotelId}/rooms/${roomId}`,
        {
          method: "PATCH",
          body: JSON.stringify({ operational_status: status }),
        },
      );
      setRooms((prev) => prev.map((r) => (r.id === roomId ? updated : r)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update room");
    }
  }

  function handleSignOut() {
    clearStoredToken();
    router.push("/login");
  }

  return (
    <main className="mx-auto max-w-4xl px-6 py-10">
      <header className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-200 pb-4">
        <div>
          <Link
            href="/"
            className="text-xs font-medium uppercase tracking-wider text-slate-500"
          >
            StayOS
          </Link>
          <h1 className="text-2xl font-semibold tracking-tight">
            Rooms &amp; Inventory
          </h1>
        </div>
        <button
          type="button"
          onClick={handleSignOut}
          className="rounded-md border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-100"
        >
          Sign out
        </button>
      </header>

      {error && (
        <p
          role="alert"
          className="mt-4 rounded-md bg-red-50 px-4 py-2.5 text-sm text-red-700"
        >
          {error}
        </p>
      )}

      {loading ? (
        <p className="mt-8 text-sm text-slate-500">Loading hotel rooms...</p>
      ) : hotels.length === 0 ? (
        <div className="mt-8 rounded-lg border border-slate-200 bg-white p-6 text-sm text-slate-600">
          Your account has no active hotel memberships yet. Ask a hotel owner or
          administrator to onboard your membership.
        </div>
      ) : (
        <div className="mt-6 space-y-6">
          <div className="flex flex-wrap items-center gap-3">
            <label htmlFor="hotel-select" className="text-sm font-medium">
              Property
            </label>
            <select
              id="hotel-select"
              value={selectedHotelId}
              onChange={(e) => handleHotelChange(e.target.value)}
              className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
            >
              {hotels.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.name} ({h.role})
                </option>
              ))}
            </select>
          </div>

          {selectedHotel?.role === "owner" && (
            <form
              onSubmit={handleCreateRoom}
              className="grid gap-3 rounded-lg border border-slate-200 bg-white p-4 sm:grid-cols-4 sm:items-end"
            >
              <div>
                <label
                  htmlFor="room-number"
                  className="block text-xs font-medium text-slate-700"
                >
                  Room number
                </label>
                <input
                  id="room-number"
                  type="text"
                  required
                  placeholder="e.g. 207"
                  value={newNumber}
                  onChange={(e) => setNewNumber(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
                />
              </div>

              <div>
                <label
                  htmlFor="room-type"
                  className="block text-xs font-medium text-slate-700"
                >
                  Room type
                </label>
                <select
                  id="room-type"
                  value={newTypeId}
                  onChange={(e) => setNewTypeId(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
                >
                  {roomTypes.map((rt) => (
                    <option key={rt.id} value={rt.id}>
                      {rt.name} (₹{(rt.nightly_rate_paise / 100).toFixed(0)})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label
                  htmlFor="room-status"
                  className="block text-xs font-medium text-slate-700"
                >
                  Initial status
                </label>
                <select
                  id="room-status"
                  value={newStatus}
                  onChange={(e) => setNewStatus(e.target.value as RoomStatus)}
                  className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
                >
                  <option value="ready">ready</option>
                  <option value="dirty">dirty</option>
                  <option value="out_of_service">out_of_service</option>
                </select>
              </div>

              <button
                type="submit"
                disabled={submitting || !newTypeId}
                className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
              >
                {submitting ? "Adding..." : "Add room"}
              </button>
            </form>
          )}

          {rooms.length === 0 ? (
            <p className="rounded-lg border border-slate-200 bg-white p-6 text-sm text-slate-600">
              No rooms configured for this hotel yet.
            </p>
          ) : (
            <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 bg-slate-50 text-xs uppercase text-slate-500">
                  <tr>
                    <th className="px-4 py-3">Room</th>
                    <th className="px-4 py-3">Type</th>
                    <th className="px-4 py-3">Capacity</th>
                    <th className="px-4 py-3">Nightly Rate</th>
                    <th className="px-4 py-3">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200">
                  {rooms.map((room) => (
                    <tr key={room.id}>
                      <td className="px-4 py-3 font-medium">{room.number}</td>
                      <td className="px-4 py-3">{room.room_type_name}</td>
                      <td className="px-4 py-3">{room.capacity} guests</td>
                      <td className="px-4 py-3">
                        ₹{(room.nightly_rate_paise / 100).toFixed(0)}
                      </td>
                      <td className="px-4 py-3">
                        <select
                          aria-label={`Status for room ${room.number}`}
                          value={room.operational_status}
                          onChange={(e) =>
                            handleStatusChange(
                              room.id,
                              e.target.value as RoomStatus,
                            )
                          }
                          disabled={
                            !["owner", "reception", "housekeeping"].includes(
                              selectedHotel?.role ?? "",
                            )
                          }
                          className="rounded border border-slate-300 bg-white px-2 py-1 text-xs"
                        >
                          <option value="ready">ready</option>
                          <option value="dirty">dirty</option>
                          <option value="out_of_service">out_of_service</option>
                        </select>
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
