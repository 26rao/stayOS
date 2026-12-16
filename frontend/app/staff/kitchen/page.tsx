"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import { AuthenticatedShell } from "@/components/shell/AuthenticatedShell";
import { IconUtensils } from "@/components/ui/icons";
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
import { useMinuteClock } from "@/lib/useMinuteClock";
import { useRealtimeSync } from "@/lib/useRealtimeSync";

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
  created_at: string;
}

const LANES: { label: string; statuses: Order["status"][] }[] = [
  { label: "Incoming", statuses: ["placed"] },
  { label: "In preparation", statuses: ["accepted", "preparing"] },
  { label: "Ready for delivery", statuses: ["ready"] },
  { label: "Delivered & cancelled", statuses: ["delivered", "cancelled"] },
];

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

function orderStatusBadge(
  status: Order["status"],
): "gold" | "warning" | "forest" | "success" | "danger" | "neutral" {
  switch (status) {
    case "placed":
      return "gold";
    case "accepted":
    case "preparing":
      return "warning";
    case "ready":
      return "forest";
    case "delivered":
      return "success";
    case "cancelled":
      return "danger";
  }
}

export default function KitchenQueuePage() {
  const { activeMembership, activeRole } = useAuth();
  const hotelId = activeMembership?.hotel_id ?? "";
  const now = useMinuteClock();

  const [orders, setOrders] = useState<Order[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const canTransition =
    activeRole !== null &&
    ["owner", "manager", "reception", "kitchen"].includes(activeRole);

  const loadOrders = useCallback(async (targetHotelId: string) => {
    if (!targetHotelId) return;
    setError(null);
    try {
      const res = await apiFetch<{ items: Order[] }>(
        `/api/v1/hotels/${targetHotelId}/orders?limit=100`,
      );
      setOrders(res.items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load orders");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!hotelId) {
      setLoading(false);
      return;
    }
    setLoading(true);
    void loadOrders(hotelId);
  }, [hotelId, loadOrders]);

  const syncKitchen = useCallback(async () => {
    if (hotelId) {
      await loadOrders(hotelId);
    }
  }, [hotelId, loadOrders]);

  const realtimeStatus = useRealtimeSync({
    path: hotelId ? `/api/v1/ws/hotels/${hotelId}` : null,
    token: getStoredToken(),
    enabled: Boolean(hotelId),
    onSync: syncKitchen,
  });

  async function handleTransition(orderId: string, targetStatus: string) {
    if (!hotelId) return;
    setError(null);
    try {
      const updated = await apiFetch<Order>(
        `/api/v1/hotels/${hotelId}/orders/${orderId}/transition`,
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

  const queueCounts = useMemo(
    () => ({
      placed: orders.filter((o) => o.status === "placed").length,
      preparing: orders.filter(
        (o) => o.status === "accepted" || o.status === "preparing",
      ).length,
      ready: orders.filter((o) => o.status === "ready").length,
    }),
    [orders],
  );

  const visibleOrders = orders.filter((o) => {
    if (statusFilter && o.status !== statusFilter) return false;
    const q = search.trim().toLowerCase();
    if (!q) return true;
    return (
      o.room_number.toLowerCase().includes(q) ||
      o.guest_name.toLowerCase().includes(q) ||
      o.items.some((i) => i.menu_item_name.toLowerCase().includes(q))
    );
  });

  return (
    <AuthenticatedShell
      title="Kitchen Preparation Queue"
      subtitle="Live room-service order tickets, kitchen prep transitions, and delivery handoff."
      allowedRoles={["owner", "manager", "reception", "kitchen"]}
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
            onRetry={() => void loadOrders(hotelId)}
          />
        )}

        <section className="grid grid-cols-3 gap-3">
          <Card className="p-4">
            <p className="text-xs text-ink-muted">Incoming Tickets</p>
            <p className="mt-1 text-xl font-semibold text-ink">
              {queueCounts.placed}
            </p>
          </Card>
          <Card className="p-4">
            <p className="text-xs text-ink-muted">In Preparation</p>
            <p className="mt-1 text-xl font-semibold text-amber-800">
              {queueCounts.preparing}
            </p>
          </Card>
          <Card className="p-4">
            <p className="text-xs text-ink-muted">Ready for Runner</p>
            <p className="mt-1 text-xl font-semibold text-forest">
              {queueCounts.ready}
            </p>
          </Card>
        </section>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap gap-1.5">
            {[
              { value: "", label: "All" },
              { value: "placed", label: "Placed" },
              { value: "accepted", label: "Accepted" },
              { value: "preparing", label: "Preparing" },
              { value: "ready", label: "Ready" },
              { value: "delivered", label: "Delivered" },
            ].map((tab) => (
              <button
                key={tab.label}
                type="button"
                onClick={() => setStatusFilter(tab.value)}
                aria-pressed={statusFilter === tab.value}
                className={`rounded-lg px-3 py-1.5 text-xs font-medium cursor-pointer ${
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
            placeholder="Search room, guest, or dish..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="h-9 w-full rounded-lg border border-border-warm bg-surface px-3 text-xs sm:w-64"
          />
        </div>

        {loading ? (
          <div className="space-y-3">
            <Skeleton className="h-24 w-full" />
            <Skeleton className="h-24 w-full" />
          </div>
        ) : visibleOrders.length === 0 ? (
          <EmptyState
            icon={<IconUtensils className="h-5 w-5" />}
            title="Kitchen queue is clear"
            description="New guest room-service orders appear automatically over real-time sync."
          />
        ) : (
          <div className="grid items-start gap-3 md:grid-cols-2 xl:grid-cols-4">
            {LANES.filter((lane) => !statusFilter || lane.statuses.some((status) => status === statusFilter)).map((lane) => {
              const history = lane.statuses.includes("delivered");
              const direction = history ? -1 : 1;
              const tickets = visibleOrders.filter((order) => lane.statuses.includes(order.status));
              tickets.sort((a, b) => direction * (Date.parse(a.created_at) - Date.parse(b.created_at)));
              return (
                <section key={lane.label} aria-label={lane.label} className="min-w-0 space-y-2 border-t-2 border-forest/35 bg-forest-soft p-2.5">
                  <h2 className="flex justify-between gap-2 px-1 text-sm font-semibold text-forest">{lane.label}<span className="tabular-nums">{tickets.length}</span></h2>
                  {tickets.length === 0 && <p className="px-1 pb-1 text-xs text-ink-muted">No matching tickets.</p>}
                  {tickets.map((order) => {
                    const minutes = Math.floor((now - Date.parse(order.created_at)) / 60_000);
                    const age = Number.isFinite(minutes) ? Math.max(0, minutes) : null;
                    return (
                      <Card key={order.id} className="p-3.5">
                        <div className="flex items-start justify-between gap-2">
                          <div>
                            <p className="font-semibold">Room {order.room_number}</p>
                            <Badge variant={orderStatusBadge(order.status)}>{order.status}</Badge>
                            <p className="mt-1 text-xs text-ink-muted">{order.guest_name}</p>
                          </div>
                          {!history && age !== null && (
                            <Badge className="shrink-0 tabular-nums" variant={age >= 30 ? "warning" : "neutral"}>{age < 1 ? "<1 min" : `${age} min`}</Badge>
                          )}
                        </div>
                        <ul className="mt-3 space-y-1 rounded-control bg-ivory p-2.5 text-sm">
                          {order.items.map((item) => (
                            <li key={item.id}><strong>{item.quantity}×</strong> {item.menu_item_name}</li>
                          ))}
                        </ul>
                        {canTransition && NEXT_ACTIONS[order.status].length > 0 && (
                          <div className="mt-3 flex flex-wrap gap-2 border-t border-border-warm pt-3">
                            {NEXT_ACTIONS[order.status].map((action) => (
                              <Button key={action.target} type="button" size="sm"
                                variant={action.target === "cancelled" ? "secondary" : "primary"}
                                onClick={() => handleTransition(order.id, action.target)}
                                className={action.target === "cancelled" ? "text-red-700 hover:bg-red-50" : undefined}
                              >
                                {action.label}
                              </Button>
                            ))}
                          </div>
                        )}
                      </Card>
                    );
                  })}
                </section>
              );
            })}
          </div>
        )}
      </div>
    </AuthenticatedShell>
  );
}
