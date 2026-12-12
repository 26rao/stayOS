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

interface Hotel {
  id: string;
  name: string;
  role: string;
}

interface NotificationItem {
  id: string;
  channel: string;
  recipient_ref: string;
  template: string;
  subject: string;
  status: string;
  created_at: string;
}

interface FailedEvent {
  id: string;
  event_type: string;
  attempts: number;
  last_error: string | null;
  failed_at: string;
}

export default function OwnerAutomationPage() {
  const router = useRouter();
  const [hotels, setHotels] = useState<Hotel[]>([]);
  const [selectedHotelId, setSelectedHotelId] = useState("");
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [failedEvents, setFailedEvents] = useState<FailedEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const selectedHotel = hotels.find((h) => h.id === selectedHotelId) ?? null;

  const loadData = useCallback(async (hotelId: string, role: string) => {
    const notifRes = await apiFetch<{ items: NotificationItem[] }>(
      `/api/v1/hotels/${hotelId}/notifications?limit=50`,
    );
    setNotifications(notifRes.items);

    if (role === "owner") {
      const failedRes = await apiFetch<{ items: FailedEvent[] }>(
        `/api/v1/hotels/${hotelId}/automation/failed-events?limit=50`,
      );
      setFailedEvents(failedRes.items);
    } else {
      setFailedEvents([]);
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
          const first = res.items[0];
          setSelectedHotelId(first.id);
          await loadData(first.id, first.role);
        }
      } catch (err) {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 401) {
          clearStoredToken();
          router.replace("/login");
          return;
        }
        setError(
          err instanceof Error ? err.message : "Failed to load automation logs",
        );
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    init();
    return () => {
      cancelled = true;
    };
  }, [loadData, router]);

  async function handleHotelChange(hotelId: string) {
    const h = hotels.find((item) => item.id === hotelId);
    setSelectedHotelId(hotelId);
    setLoading(true);
    setError(null);
    try {
      await loadData(hotelId, h?.role ?? "");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load automation logs",
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="mx-auto max-w-4xl space-y-6 px-6 py-10">
      <header className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-200 pb-4">
        <div>
          <Link
            href="/"
            className="text-xs font-medium uppercase tracking-wider text-slate-500"
          >
            StayOS
          </Link>
          <h1 className="text-2xl font-semibold tracking-tight">
            Automation &amp; Notifications
          </h1>
        </div>
        <Link
          href="/owner/rooms"
          className="rounded-md border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-100"
        >
          Rooms
        </Link>
      </header>

      {error && (
        <p
          role="alert"
          className="rounded-md bg-red-50 px-4 py-2.5 text-sm text-red-700"
        >
          {error}
        </p>
      )}

      {loading ? (
        <p className="text-sm text-slate-500">Loading automation history...</p>
      ) : hotels.length === 0 ? (
        <p className="rounded-lg border border-slate-200 bg-white p-6 text-sm text-slate-600">
          No active hotel memberships found.
        </p>
      ) : (
        <>
          <select
            aria-label="Property"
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

          <section className="rounded-lg border border-slate-200 bg-white p-5">
            <h2 className="text-base font-semibold">Recent Notifications</h2>
            {notifications.length === 0 ? (
              <p className="mt-2 text-sm text-slate-500">
                No notifications recorded yet.
              </p>
            ) : (
              <ul className="mt-3 divide-y divide-slate-200 text-sm">
                {notifications.map((n) => (
                  <li key={n.id} className="flex justify-between gap-4 py-2.5">
                    <div>
                      <p className="font-medium">{n.subject}</p>
                      <p className="text-xs text-slate-500">
                        {n.channel} · {n.template} · {n.recipient_ref}
                      </p>
                    </div>
                    <span className="text-xs font-medium uppercase">
                      {n.status}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>

          {selectedHotel?.role === "owner" && (
            <section className="rounded-lg border border-slate-200 bg-white p-5">
              <h2 className="text-base font-semibold">
                Failed Outbox Events (Dead Letter)
              </h2>
              {failedEvents.length === 0 ? (
                <p className="mt-2 text-sm text-slate-500">
                  No failed automation events.
                </p>
              ) : (
                <ul className="mt-3 divide-y divide-slate-200 text-sm">
                  {failedEvents.map((ev) => (
                    <li key={ev.id} className="py-2.5">
                      <p className="font-medium">
                        {ev.event_type} ({ev.attempts} attempts)
                      </p>
                      <p className="text-xs text-red-700">
                        {ev.last_error ?? "Unknown error"}
                      </p>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}
        </>
      )}
    </main>
  );
}
