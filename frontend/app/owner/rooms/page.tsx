"use client";

import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";

import { AuthenticatedShell } from "@/components/shell/AuthenticatedShell";
import { IconBed } from "@/components/ui/icons";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  Skeleton,
} from "@/components/ui/primitives";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";

type RoomStatus = "ready" | "dirty" | "out_of_service";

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

function statusBadgeVariant(
  status: RoomStatus,
): "success" | "warning" | "danger" {
  switch (status) {
    case "ready":
      return "success";
    case "dirty":
      return "warning";
    case "out_of_service":
      return "danger";
  }
}

export default function OwnerRoomsPage() {
  const { activeMembership, activeRole } = useAuth();
  const [roomTypes, setRoomTypes] = useState<RoomType[]>([]);
  const [rooms, setRooms] = useState<Room[]>([]);
  const [statusFilter, setStatusFilter] = useState<"" | RoomStatus>("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [newNumber, setNewNumber] = useState("");
  const [newTypeId, setNewTypeId] = useState("");
  const [newStatus, setNewStatus] = useState<RoomStatus>("ready");
  const [submitting, setSubmitting] = useState(false);

  const hotelId = activeMembership?.hotel_id ?? "";
  const canUpdateStatus =
    activeRole !== null &&
    ["owner", "manager", "reception", "housekeeping"].includes(activeRole);

  const loadHotelData = useCallback(async (targetHotelId: string) => {
    if (!targetHotelId) return;
    setLoading(true);
    setError(null);
    try {
      const [rtRes, roomsRes] = await Promise.all([
        apiFetch<{ items: RoomType[] }>(
          `/api/v1/hotels/${targetHotelId}/room-types?limit=100`,
        ),
        apiFetch<{ items: Room[] }>(
          `/api/v1/hotels/${targetHotelId}/rooms?limit=100`,
        ),
      ]);
      setRoomTypes(rtRes.items);
      setRooms(roomsRes.items);
      if (rtRes.items.length > 0) {
        setNewTypeId((prev) => prev || rtRes.items[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load rooms");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!hotelId) {
      setLoading(false);
      return;
    }
    void loadHotelData(hotelId);
  }, [hotelId, loadHotelData]);

  async function handleCreateRoom(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!hotelId || !newTypeId) return;
    setSubmitting(true);
    setError(null);
    try {
      const created = await apiFetch<Room>(`/api/v1/hotels/${hotelId}/rooms`, {
        method: "POST",
        body: JSON.stringify({
          type_id: newTypeId,
          number: newNumber.trim(),
          operational_status: newStatus,
        }),
      });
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
    if (!hotelId) return;
    setError(null);
    try {
      const updated = await apiFetch<Room>(
        `/api/v1/hotels/${hotelId}/rooms/${roomId}`,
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

  const counts = useMemo(
    () => ({
      total: rooms.length,
      ready: rooms.filter((r) => r.operational_status === "ready").length,
      dirty: rooms.filter((r) => r.operational_status === "dirty").length,
      oos: rooms.filter((r) => r.operational_status === "out_of_service").length,
    }),
    [rooms],
  );

  const visibleRooms = statusFilter
    ? rooms.filter((r) => r.operational_status === statusFilter)
    : rooms;

  return (
    <AuthenticatedShell
      title="Rooms & Readiness"
      subtitle="Monitor floor readiness, housekeeping turnover status, and property room inventory."
      allowedRoles={["owner", "manager", "reception", "housekeeping"]}
    >
      <div className="space-y-6">
        {error && (
          <ErrorBanner
            message={error}
            onRetry={() => void loadHotelData(hotelId)}
          />
        )}

        {/* Readiness Summary Cards */}
        <section className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Card className="p-4">
            <p className="text-xs text-ink-muted">Total Rooms</p>
            <p className="mt-1 text-2xl font-semibold text-ink">{counts.total}</p>
          </Card>
          <Card className="p-4">
            <p className="text-xs text-ink-muted">Ready for Check-In</p>
            <p className="mt-1 text-2xl font-semibold text-emerald-800">
              {counts.ready}
            </p>
          </Card>
          <Card className="p-4">
            <p className="text-xs text-ink-muted">Needs Cleaning</p>
            <p className="mt-1 text-2xl font-semibold text-amber-800">
              {counts.dirty}
            </p>
          </Card>
          <Card className="p-4">
            <p className="text-xs text-ink-muted">Out of Service</p>
            <p className="mt-1 text-2xl font-semibold text-red-700">
              {counts.oos}
            </p>
          </Card>
        </section>

        {/* Owner-Only Room Creation */}
        {activeRole === "owner" && (
          <Card className="p-5">
            <h2 className="text-sm font-semibold text-ink">Add Property Room</h2>
            <form
              onSubmit={handleCreateRoom}
              className="mt-3 grid gap-3 sm:grid-cols-4 sm:items-end"
            >
              <div>
                <label
                  htmlFor="room-number"
                  className="block text-xs font-medium text-ink-muted"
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
                  className="mt-1 h-10 w-full rounded-lg border border-border-warm bg-surface px-3 text-sm"
                />
              </div>

              <div>
                <label
                  htmlFor="room-type"
                  className="block text-xs font-medium text-ink-muted"
                >
                  Room type
                </label>
                <select
                  id="room-type"
                  value={newTypeId}
                  onChange={(e) => setNewTypeId(e.target.value)}
                  className="mt-1 h-10 w-full rounded-lg border border-border-warm bg-surface px-3 text-sm"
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
                  className="block text-xs font-medium text-ink-muted"
                >
                  Initial status
                </label>
                <select
                  id="room-status"
                  value={newStatus}
                  onChange={(e) => setNewStatus(e.target.value as RoomStatus)}
                  className="mt-1 h-10 w-full rounded-lg border border-border-warm bg-surface px-3 text-sm"
                >
                  <option value="ready">ready</option>
                  <option value="dirty">dirty</option>
                  <option value="out_of_service">out_of_service</option>
                </select>
              </div>

              <Button type="submit" disabled={submitting || !newTypeId}>
                {submitting ? "Adding..." : "Add room"}
              </Button>
            </form>
          </Card>
        )}

        {/* Filter Bar */}
        <div className="flex flex-wrap items-center gap-2">
          {(
            [
              { value: "", label: "All rooms" },
              { value: "ready", label: "Ready" },
              { value: "dirty", label: "Dirty" },
              { value: "out_of_service", label: "Out of service" },
            ] as const
          ).map((f) => (
            <button
              key={f.label}
              type="button"
              onClick={() => setStatusFilter(f.value)}
              className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer ${
                statusFilter === f.value
                  ? "bg-forest text-white"
                  : "border border-border-warm bg-surface text-ink-muted hover:text-ink"
              }`}
            >
              {f.label}
            </button>
          ))}
        </div>

        {loading ? (
          <Skeleton className="h-56 w-full" />
        ) : visibleRooms.length === 0 ? (
          <EmptyState
            icon={<IconBed className="h-5 w-5" />}
            title="No rooms match this filter"
            description="Adjust the readiness filter or add rooms as the property owner."
          />
        ) : (
          <Card className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-border-warm bg-ivory/70 text-xs uppercase text-ink-muted">
                <tr>
                  <th className="px-4 py-3">Room</th>
                  <th className="px-4 py-3">Category</th>
                  <th className="px-4 py-3">Capacity</th>
                  <th className="px-4 py-3">Nightly Rate</th>
                  <th className="px-4 py-3">Readiness</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border-warm">
                {visibleRooms.map((room) => (
                  <tr key={room.id} className="hover:bg-ivory/40">
                    <td className="px-4 py-3 font-semibold text-ink">
                      Room {room.number}
                    </td>
                    <td className="px-4 py-3 text-ink-muted">
                      {room.room_type_name}
                    </td>
                    <td className="px-4 py-3 text-ink-muted">
                      {room.capacity} guests
                    </td>
                    <td className="px-4 py-3 font-medium text-ink">
                      ₹{(room.nightly_rate_paise / 100).toFixed(0)}
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex items-center gap-2">
                        <Badge variant={statusBadgeVariant(room.operational_status)}>
                          {room.operational_status}
                        </Badge>
                        <select
                          aria-label={`Status for room ${room.number}`}
                          value={room.operational_status}
                          onChange={(e) =>
                            handleStatusChange(
                              room.id,
                              e.target.value as RoomStatus,
                            )
                          }
                          disabled={!canUpdateStatus}
                          className="h-8 rounded-lg border border-border-warm bg-surface px-2 text-xs text-ink disabled:opacity-50"
                        >
                          <option value="ready">ready</option>
                          <option value="dirty">dirty</option>
                          <option value="out_of_service">out_of_service</option>
                        </select>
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
