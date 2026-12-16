"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";

import { AuthenticatedShell } from "@/components/shell/AuthenticatedShell";
import {
  IconAlertTriangle,
  IconBed,
  IconBell,
  IconCalendar,
  IconClipboardList,
  IconPackage,
  IconUtensils,
} from "@/components/ui/icons";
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
import { hotelDate } from "@/lib/hotelDate";
import { useMinuteClock } from "@/lib/useMinuteClock";
import { useRealtimeSync } from "@/lib/useRealtimeSync";

interface ReservationItem {
  id: string;
  booking_reference: string;
  guest_name: string;
  room_number: string;
  room_type_name: string;
  arrival_date: string;
  departure_date: string;
  status: "confirmed" | "checked_in" | "checked_out" | "cancelled";
  stay_id: string | null;
}

interface RoomItem {
  id: string;
  number: string;
  operational_status: "ready" | "dirty" | "out_of_service";
}

interface StaffTaskItem {
  id: string;
  room_number: string;
  department: "housekeeping" | "maintenance";
  title: string;
  status: "pending" | "assigned" | "in_progress" | "completed";
  due_at: string;
  assigned_membership_id: string | null;
}

interface InventoryItem {
  id: string;
  name: string;
  unit: string;
  quantity: string;
  reorder_threshold: string;
  is_low_stock: boolean;
}

interface NotificationItem {
  id: string;
  subject: string;
  channel: string;
  created_at: string;
}

export default function ManagerHubPage() {
  const { activeMembership } = useAuth();
  const hotelId = activeMembership?.hotel_id ?? "";
  const now = useMinuteClock();
  const today = hotelDate(activeMembership?.hotel_timezone, new Date(now));

  const [reservations, setReservations] = useState<ReservationItem[]>([]);
  const [rooms, setRooms] = useState<RoomItem[]>([]);
  const [tasks, setTasks] = useState<StaffTaskItem[]>([]);
  const [inventory, setInventory] = useState<InventoryItem[]>([]);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadSnapshot = useCallback(async (targetHotelId: string) => {
    if (!targetHotelId) return;
    setError(null);
    try {
      const [resRes, roomsRes, tasksRes, invRes, notifRes] = await Promise.all([
        apiFetch<{ items: ReservationItem[] }>(
          `/api/v1/hotels/${targetHotelId}/reservations?limit=100`,
        ),
        apiFetch<{ items: RoomItem[] }>(
          `/api/v1/hotels/${targetHotelId}/rooms?limit=100`,
        ),
        apiFetch<{ items: StaffTaskItem[] }>(
          `/api/v1/hotels/${targetHotelId}/tasks?limit=100`,
        ),
        apiFetch<{ items: InventoryItem[] }>(
          `/api/v1/hotels/${targetHotelId}/inventory?limit=100`,
        ),
        apiFetch<{ items: NotificationItem[] }>(
          `/api/v1/hotels/${targetHotelId}/notifications?limit=10`,
        ),
      ]);
      setReservations(resRes.items);
      setRooms(roomsRes.items);
      setTasks(tasksRes.items);
      setInventory(invRes.items);
      setNotifications(notifRes.items);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load operations snapshot",
      );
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
    void loadSnapshot(hotelId);
  }, [hotelId, loadSnapshot]);

  const realtimeStatus = useRealtimeSync({
    path: hotelId ? `/api/v1/ws/hotels/${hotelId}` : null,
    token: getStoredToken(),
    enabled: Boolean(hotelId),
    onSync: () => (hotelId ? loadSnapshot(hotelId) : undefined),
  });

  async function handleQuickAssign(taskId: string) {
    if (!hotelId) return;
    setError(null);
    try {
      const updated = await apiFetch<StaffTaskItem>(
        `/api/v1/hotels/${hotelId}/tasks/${taskId}/assign`,
        { method: "POST", body: JSON.stringify({}) },
      );
      setTasks((prev) => prev.map((t) => (t.id === taskId ? updated : t)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not assign task");
    }
  }

  const summary = useMemo(() => {
    const dueArrivals = reservations.filter((r) => r.status === "confirmed" && r.arrival_date <= today);
    const activeStays = reservations.filter((r) => r.status === "checked_in");
    const dueDepartures = activeStays.filter((r) => r.departure_date <= today);
    const arrivals = dueArrivals.filter((r) => r.arrival_date === today);
    const departures = dueDepartures.filter((r) => r.departure_date === today);
    const openTasks = tasks.filter((t) => t.status !== "completed").sort((a, b) => Date.parse(a.due_at) - Date.parse(b.due_at));
    const overdueTasks = openTasks.filter(
      (t) => Date.parse(t.due_at) < now,
    );
    const hkOpen = openTasks.filter((t) => t.department === "housekeeping").length;
    const maintOpen = openTasks.filter((t) => t.department === "maintenance").length;
    const readyRooms = rooms.filter((r) => r.operational_status === "ready").length;
    const dirtyRooms = rooms.filter((r) => r.operational_status === "dirty").length;
    const lowStock = inventory.filter((i) => i.is_low_stock);
    return {
      arrivals,
      departures,
      carryover: dueArrivals.length + dueDepartures.length - arrivals.length - departures.length,
      activeStays: activeStays.length,
      openTasks,
      overdueTasks,
      hkOpen,
      maintOpen,
      readyRooms,
      dirtyRooms,
      outOfServiceRooms: rooms.length - readyRooms - dirtyRooms,
      lowStock,
    };
  }, [inventory, reservations, rooms, tasks, today, now]);

  return (
    <AuthenticatedShell
      title="Manager Operations Hub"
      subtitle="Shift control center for arrivals, room readiness, overdue requests, and department workload."
      allowedRoles={["owner", "manager"]}
      actions={
        realtimeStatus !== "idle" ? (
          <Badge variant={realtimeStatus === "live" ? "success" : "neutral"}>
            Sync: {realtimeStatus}
          </Badge>
        ) : undefined
      }
    >
      <div className="space-y-6">
        {error && (
          <ErrorBanner
            message={error}
            onRetry={() => void loadSnapshot(hotelId)}
          />
        )}

        {loading ? (
          <div className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <Skeleton className="h-24 w-full" />
              <Skeleton className="h-24 w-full" />
              <Skeleton className="h-24 w-full" />
              <Skeleton className="h-24 w-full" />
            </div>
            <Skeleton className="h-64 w-full" />
          </div>
        ) : (
          <>
            {/* Compact Operational Counters */}
            <section className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <Card className="p-4">
                <p className="text-xs font-medium text-ink-muted">
                  Today’s arrivals / departures
                </p>
                <p className="mt-1.5 text-2xl font-semibold text-ink">
                  {summary.arrivals.length} / {summary.departures.length}
                </p>
                <p className="mt-1 text-xs text-ink-muted">{summary.activeStays} in house{summary.carryover > 0 ? ` · ${summary.carryover} carried over` : ""}</p>
                <Link
                  href="/staff/reservations"
                  className="mt-1 inline-block text-xs font-medium text-forest hover:underline"
                >
                  Manage desk →
                </Link>
              </Card>

              <Card className="p-4">
                <p className="text-xs font-medium text-ink-muted">
                  Room Readiness
                </p>
                <p className="mt-1.5 text-2xl font-semibold text-ink">
                  {summary.readyRooms}{" "}
                  <span className="text-sm font-normal text-ink-muted">
                    ready · {summary.dirtyRooms} to clean
                  </span>
                </p>
                <p className="mt-1 text-xs text-ink-muted">{summary.outOfServiceRooms} out of service</p>
                <Link
                  href="/owner/rooms"
                  className="mt-1 inline-block text-xs font-medium text-forest hover:underline"
                >
                  Update rooms →
                </Link>
              </Card>

              <Card className="p-4">
                <div className="flex items-center justify-between">
                  <p className="text-xs font-medium text-ink-muted">
                    Department Queue
                  </p>
                  {summary.overdueTasks.length > 0 && (
                    <Badge variant="danger">
                      {summary.overdueTasks.length} overdue
                    </Badge>
                  )}
                </div>
                <p className="mt-1.5 text-2xl font-semibold text-ink">
                  {summary.openTasks.length} open
                </p>
                <p className="mt-1 text-xs text-ink-muted">
                  HK {summary.hkOpen} · Maint {summary.maintOpen}
                </p>
              </Card>

              <Card className="p-4">
                <p className="text-xs font-medium text-ink-muted">
                  Stock &amp; Alerts
                </p>
                <p className="mt-1.5 text-2xl font-semibold text-amber-800">
                  {summary.lowStock.length} low stock
                </p>
                <Link
                  href="/owner/inventory"
                  className="mt-1 inline-block text-xs font-medium text-forest hover:underline"
                >
                  Inspect pantry →
                </Link>
              </Card>
            </section>

            <Card className="border-forest/15 bg-forest-soft p-5">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h2 className="font-semibold text-forest">Front desk today</h2>
                <time dateTime={today} className="text-xs text-ink-muted">{today}</time>
              </div>
              <div className="mt-3 grid gap-4 sm:grid-cols-2">
                {[{ label: "Arriving", items: summary.arrivals }, { label: "Leaving", items: summary.departures }].map(({ label, items }) => (
                  <section key={label} className="rounded-control bg-surface p-3">
                    <h3 className="text-sm font-medium">{label}</h3>
                    {items.length ? <ul className="mt-1 divide-y divide-border-warm">
                      {items.slice(0, 4).map((stay) => <li key={stay.id} className="flex justify-between gap-2 py-1.5 text-sm"><span>{stay.guest_name}</span><span className="shrink-0 text-ink-muted">Room {stay.room_number}</span></li>)}
                    </ul> : <p className="mt-1 text-xs text-ink-muted">No rooms due today.</p>}
                    {items.length > 4 && <Link href="/staff/reservations" className="mt-1 block text-xs font-medium underline">View all {items.length}</Link>}
                  </section>
                ))}
              </div>
            </Card>

            {/* Actionable Operational Queues */}
            <section className="grid gap-6 lg:grid-cols-2">
              <Card className="p-5">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <IconAlertTriangle className="h-4 w-4 text-amber-700" />
                    <h2 className="text-base font-semibold text-ink">
                      Pending &amp; Overdue Tasks
                    </h2>
                  </div>
                  <Link
                    href="/staff/tasks"
                    className="text-xs font-semibold text-forest hover:underline"
                  >
                    Full task board →
                  </Link>
                </div>

                {summary.openTasks.length === 0 ? (
                  <div className="mt-4">
                    <EmptyState
                      title="All department tasks completed"
                      description="No open housekeeping or maintenance requests right now."
                    />
                  </div>
                ) : (
                  <ul className="mt-4 divide-y divide-border-warm text-sm">
                    {summary.openTasks.slice(0, 6).map((task) => {
                      const isOverdue =
                        Date.parse(task.due_at) < now;
                      return (
                        <li
                          key={task.id}
                          className="flex flex-wrap items-center justify-between gap-2 py-3"
                        >
                          <div>
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span className="font-semibold text-ink">
                                Room {task.room_number}
                              </span>
                              <Badge variant="neutral">{task.department}</Badge>
                              {isOverdue && (
                                <Badge variant="danger">Overdue</Badge>
                              )}
                            </div>
                            <p className="mt-0.5 text-xs text-ink-muted">
                              {task.title}
                            </p>
                          </div>
                          {task.status === "pending" ? (
                            <Button
                              type="button"
                              size="sm"
                              onClick={() => handleQuickAssign(task.id)}
                            >
                              Auto-assign
                            </Button>
                          ) : (
                            <Badge variant="forest">{task.status}</Badge>
                          )}
                        </li>
                      );
                    })}
                  </ul>
                )}
              </Card>

              <Card className="p-5">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <IconCalendar className="h-4 w-4 text-forest" />
                    <h2 className="text-base font-semibold text-ink">
                      Arrivals &amp; Checked-In Guests
                    </h2>
                  </div>
                  <Link
                    href="/staff/reservations"
                    className="text-xs font-semibold text-forest hover:underline"
                  >
                    Reception calendar →
                  </Link>
                </div>

                {reservations.length === 0 ? (
                  <div className="mt-4">
                    <EmptyState
                      title="No reservations scheduled"
                      description="Confirmed bookings will appear here for check-in and assignment."
                    />
                  </div>
                ) : (
                  <ul className="mt-4 divide-y divide-border-warm text-sm">
                    {reservations.slice(0, 6).map((r) => (
                      <li
                        key={r.id}
                        className="flex items-center justify-between gap-3 py-3"
                      >
                        <div>
                          <p className="font-medium text-ink">
                            {r.guest_name} · Room {r.room_number}
                          </p>
                          <p className="text-xs text-ink-muted">
                            {r.booking_reference} · {r.arrival_date} →{" "}
                            {r.departure_date}
                          </p>
                        </div>
                        <Badge
                          variant={
                            r.status === "checked_in"
                              ? "success"
                              : r.status === "confirmed"
                                ? "gold"
                                : "neutral"
                          }
                        >
                          {r.status}
                        </Badge>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
            </section>

            {/* Quick Department Launchers + Recent Alerts */}
            <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
              {[
                { label: "Reservations", href: "/staff/reservations", icon: IconCalendar },
                { label: "Rooms", href: "/owner/rooms", icon: IconBed },
                { label: "Staff Tasks", href: "/staff/tasks", icon: IconClipboardList },
                { label: "Kitchen Queue", href: "/staff/kitchen", icon: IconUtensils },
                { label: "Low Stock", href: "/owner/inventory", icon: IconPackage },
              ].map((item) => {
                const Icon = item.icon;
                return (
                  <Link key={item.href} href={item.href}>
                    <Card className="flex items-center gap-3 p-4 transition-colors hover:border-forest/40">
                      <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-forest-soft text-forest">
                        <Icon className="h-4 w-4" />
                      </span>
                      <span className="text-sm font-medium text-ink">
                        {item.label}
                      </span>
                    </Card>
                  </Link>
                );
              })}
            </section>

            {notifications.length > 0 && (
              <Card className="p-5">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <IconBell className="h-4 w-4 text-forest" />
                    <h2 className="text-sm font-semibold text-ink">
                      Recent Operational Alerts
                    </h2>
                  </div>
                  <Link
                    href="/owner/automation"
                    className="text-xs font-medium text-forest hover:underline"
                  >
                    View all →
                  </Link>
                </div>
                <ul className="mt-3 divide-y divide-border-warm text-xs">
                  {notifications.slice(0, 4).map((n) => (
                    <li
                      key={n.id}
                      className="flex justify-between gap-2 py-2 text-ink-muted"
                    >
                      <span className="font-medium text-ink">{n.subject}</span>
                      <span>{new Date(n.created_at).toLocaleString()}</span>
                    </li>
                  ))}
                </ul>
              </Card>
            )}
          </>
        )}
      </div>
    </AuthenticatedShell>
  );
}
