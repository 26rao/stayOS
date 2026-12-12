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

interface OrderItem {
  id: string;
  menu_item_name: string;
  quantity: number;
}

interface Order {
  id: string;
  room_number: string;
  guest_name: string;
  status:
    | "placed"
    | "accepted"
    | "preparing"
    | "ready"
    | "delivered"
    | "cancelled";
  total_paise: number;
  items: OrderItem[];
}

const NEXT_ACTIONS: Record<
  Order["status"],
  Array<{ label: string; target: string }>
> = {
  placed: [
    { label: "Accept", target: "accepted" },
    { label: "Cancel", target: "cancelled" },
  ],
  accepted: [
    { label: "Start preparing", target: "preparing" },
    { label: "Cancel", target: "cancelled" },
  ],
  preparing: [{ label: "Mark ready", target: "ready" }],
  ready: [{ label: "Mark delivered", target: "delivered" }],
  delivered: [],
  cancelled: [],
};

export default function KitchenQueuePage() {
  const router = useRouter();
  const [hotels, setHotels] = useState<Hotel[]>([]);
  const [selectedHotelId, setSelectedHotelId] = useState("");
  const [orders, setOrders] = useState<Order[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const selectedHotel = hotels.find((h) => h.id === selectedHotelId) ?? null;
  const canTransition = ["owner", "reception", "kitchen"].includes(
    selectedHotel?.role ?? "",
  );

  const loadOrders = useCallback(async (hotelId: string, status: string) => {
    const qs = new URLSearchParams({ limit: "100" });
    if (status) qs.set("status", status);
    const res = await apiFetch<{ items: Order[] }>(
      `/api/v1/hotels/${hotelId}/orders?${qs.toString()}`,
    );
    setOrders(res.items);
  }, []);

  const syncKitchen = useCallback(async () => {
    if (selectedHotelId) {
      await loadOrders(selectedHotelId, statusFilter);
    }
  }, [loadOrders, selectedHotelId, statusFilter]);

  const realtimeStatus = useRealtimeSync({
    path: selectedHotelId ? `/api/v1/ws/hotels/${selectedHotelId}` : null,
    token: getStoredToken(),
    enabled: Boolean(selectedHotelId),
    onSync: syncKitchen,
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
          await loadOrders(firstId, "");
        }
      } catch (err) {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 401) {
          clearStoredToken();
          router.replace("/login");
          return;
        }
        setError(err instanceof Error ? err.message : "Failed to load orders");
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    init();
    return () => {
      cancelled = true;
    };
  }, [loadOrders, router]);

  async function handleFilterChange(hotelId: string, status: string) {
    setSelectedHotelId(hotelId);
    setStatusFilter(status);
    setLoading(true);
    setError(null);
    try {
      await loadOrders(hotelId, status);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load orders");
    } finally {
      setLoading(false);
    }
  }

  async function handleTransition(orderId: string, targetStatus: string) {
    if (!selectedHotelId) return;
    setError(null);
    try {
      const updated = await apiFetch<Order>(
        `/api/v1/hotels/${selectedHotelId}/orders/${orderId}/transition`,
        {
          method: "POST",
          body: JSON.stringify({ target_status: targetStatus }),
        },
      );
      setOrders((prev) => prev.map((o) => (o.id === orderId ? updated : o)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update order");
    }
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
            Kitchen Order Queue
          </h1>
          {realtimeStatus !== "idle" && (
            <p className="text-xs text-slate-500">Sync: {realtimeStatus}</p>
          )}
        </div>
        <Link
          href="/staff/reservations"
          className="rounded-md border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-100"
        >
          Reception
        </Link>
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
        <p className="mt-8 text-sm text-slate-500">Loading kitchen queue...</p>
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
              aria-label="Order status filter"
              value={statusFilter}
              onChange={(e) =>
                handleFilterChange(selectedHotelId, e.target.value)
              }
              className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
            >
              <option value="">All statuses</option>
              <option value="placed">placed</option>
              <option value="accepted">accepted</option>
              <option value="preparing">preparing</option>
              <option value="ready">ready</option>
              <option value="delivered">delivered</option>
              <option value="cancelled">cancelled</option>
            </select>
          </div>

          {orders.length === 0 ? (
            <p className="rounded-lg border border-slate-200 bg-white p-6 text-sm text-slate-600">
              No orders in this queue.
            </p>
          ) : (
            <ul className="space-y-3">
              {orders.map((order) => (
                <li
                  key={order.id}
                  className="rounded-lg border border-slate-200 bg-white p-4 text-sm"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <span className="font-semibold">
                        Room {order.room_number}
                      </span>{" "}
                      · {order.guest_name} ·{" "}
                      <span className="font-medium uppercase">
                        {order.status}
                      </span>
                    </div>
                    <span className="font-medium">
                      ₹{(order.total_paise / 100).toFixed(0)}
                    </span>
                  </div>
                  <p className="mt-1 text-slate-600">
                    {order.items
                      .map((i) => `${i.quantity}× ${i.menu_item_name}`)
                      .join(", ")}
                  </p>
                  {canTransition && NEXT_ACTIONS[order.status].length > 0 && (
                    <div className="mt-3 flex flex-wrap gap-2">
                      {NEXT_ACTIONS[order.status].map((action) => (
                        <button
                          key={action.target}
                          type="button"
                          onClick={() =>
                            handleTransition(order.id, action.target)
                          }
                          className={`rounded px-3 py-1 text-xs font-medium ${
                            action.target === "cancelled"
                              ? "border border-red-300 text-red-700 hover:bg-red-50"
                              : "bg-slate-900 text-white hover:bg-slate-800"
                          }`}
                        >
                          {action.label}
                        </button>
                      ))}
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </main>
  );
}
