"use client";

import { useCallback, useEffect, useState } from "react";

import { AuthenticatedShell } from "@/components/shell/AuthenticatedShell";
import { IconAlertTriangle, IconBell } from "@/components/ui/icons";
import {
  Badge,
  Card,
  EmptyState,
  ErrorBanner,
  Skeleton,
} from "@/components/ui/primitives";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";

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
  const { activeMembership, activeRole } = useAuth();
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [failedEvents, setFailedEvents] = useState<FailedEvent[]>([]);
  const [channelFilter, setChannelFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const hotelId = activeMembership?.hotel_id ?? "";

  const loadData = useCallback(
    async (targetHotelId: string, role: string | null, channel: string) => {
      if (!targetHotelId) return;
      setLoading(true);
      setError(null);
      try {
        const qs = new URLSearchParams({ limit: "50" });
        if (channel) qs.set("channel", channel);
        const notifRes = await apiFetch<{ items: NotificationItem[] }>(
          `/api/v1/hotels/${targetHotelId}/notifications?${qs.toString()}`,
        );
        setNotifications(notifRes.items);

        if (role === "owner") {
          const failedRes = await apiFetch<{ items: FailedEvent[] }>(
            `/api/v1/hotels/${targetHotelId}/automation/failed-events?limit=50`,
          );
          setFailedEvents(failedRes.items);
        } else {
          setFailedEvents([]);
        }
      } catch (err) {
        setError(
          err instanceof Error ? err.message : "Failed to load automation logs",
        );
      } finally {
        setLoading(false);
      }
    },
    [],
  );

  useEffect(() => {
    if (!hotelId) {
      setLoading(false);
      return;
    }
    void loadData(hotelId, activeRole, channelFilter);
  }, [activeRole, channelFilter, hotelId, loadData]);

  return (
    <AuthenticatedShell
      title="Automation & Alerts"
      subtitle="Outbox notifications, scheduled arrival/escalation alerts, and dead-letter monitoring."
      allowedRoles={["owner", "manager", "reception"]}
    >
      <div className="space-y-6">
        {error && (
          <ErrorBanner
            message={error}
            onRetry={() => void loadData(hotelId, activeRole, channelFilter)}
          />
        )}

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            {[
              { value: "", label: "All channels" },
              { value: "in_app", label: "In-App" },
              { value: "email", label: "Email" },
            ].map((tab) => (
              <button
                key={tab.label}
                type="button"
                onClick={() => setChannelFilter(tab.value)}
                className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer ${
                  channelFilter === tab.value
                    ? "bg-forest text-white"
                    : "border border-border-warm bg-surface text-ink-muted hover:text-ink"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
          <Badge variant="neutral">{notifications.length} notification(s)</Badge>
        </div>

        {loading ? (
          <div className="space-y-4">
            <Skeleton className="h-48 w-full" />
            <Skeleton className="h-32 w-full" />
          </div>
        ) : (
          <>
            <Card className="p-6">
              <div className="flex items-center gap-2">
                <IconBell className="h-4 w-4 text-forest" />
                <h2 className="text-base font-semibold text-ink">
                  Dispatched Notifications
                </h2>
              </div>
              {notifications.length === 0 ? (
                <div className="mt-4">
                  <EmptyState
                    title="No notifications recorded yet"
                    description="Arrival reminders, task escalations, and low-stock alerts appear here once dispatched."
                  />
                </div>
              ) : (
                <ul className="mt-4 divide-y divide-border-warm text-sm">
                  {notifications.map((n) => (
                    <li
                      key={n.id}
                      className="flex flex-wrap items-center justify-between gap-3 py-3"
                    >
                      <div>
                        <p className="font-medium text-ink">{n.subject}</p>
                        <p className="mt-0.5 text-xs text-ink-muted">
                          {n.channel} · {n.template} · {n.recipient_ref} ·{" "}
                          {new Date(n.created_at).toLocaleString()}
                        </p>
                      </div>
                      <Badge
                        variant={
                          n.status === "sent" ? "success" : "warning"
                        }
                      >
                        {n.status}
                      </Badge>
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            {activeRole === "owner" && (
              <Card className="p-6">
                <div className="flex items-center gap-2">
                  <IconAlertTriangle className="h-4 w-4 text-amber-700" />
                  <h2 className="text-base font-semibold text-ink">
                    Failed Outbox Events (Owner Dead-Letter Queue)
                  </h2>
                </div>
                {failedEvents.length === 0 ? (
                  <p className="mt-3 text-sm text-ink-muted">
                    No failed automation outbox events.
                  </p>
                ) : (
                  <ul className="mt-3 divide-y divide-border-warm text-sm">
                    {failedEvents.map((ev) => (
                      <li key={ev.id} className="py-3">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-medium text-ink">
                            {ev.event_type}
                          </span>
                          <Badge variant="danger">{ev.attempts} attempts</Badge>
                        </div>
                        <p className="mt-1 text-xs text-red-700">
                          {ev.last_error ?? "Unknown error"}
                        </p>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
            )}
          </>
        )}
      </div>
    </AuthenticatedShell>
  );
}
