"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";

import { AuthenticatedShell } from "@/components/shell/AuthenticatedShell";
import { IconClipboardList } from "@/components/ui/icons";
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

interface StaffTask {
  id: string;
  room_number: string;
  assigned_membership_id: string | null;
  department: "housekeeping" | "maintenance";
  title: string;
  status: "pending" | "assigned" | "in_progress" | "completed";
  due_at: string;
  escalated_at?: string | null;
}

function taskStatusBadge(
  status: StaffTask["status"],
): "gold" | "warning" | "forest" | "success" {
  switch (status) {
    case "pending":
      return "gold";
    case "assigned":
      return "warning";
    case "in_progress":
      return "forest";
    case "completed":
      return "success";
  }
}

export default function StaffTasksPage() {
  const { activeMembership, activeRole } = useAuth();
  const hotelId = activeMembership?.hotel_id ?? "";
  const now = useMinuteClock();

  const [tasks, setTasks] = useState<StaffTask[]>([]);
  const [deptFilter, setDeptFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [urgency, setUrgency] = useState("all");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const isDeptStaff =
    activeRole === "housekeeping" || activeRole === "maintenance";
  const canOperate =
    activeRole !== null &&
    ["owner", "manager", "reception", "housekeeping", "maintenance"].includes(
      activeRole,
    );

  const loadTasks = useCallback(
    async (targetHotelId: string, dept: string, status: string) => {
      if (!targetHotelId) return;
      setError(null);
      try {
        const qs = new URLSearchParams({ limit: "100" });
        if (dept && !isDeptStaff) qs.set("department", dept);
        if (status) qs.set("status", status);
        const res = await apiFetch<{ items: StaffTask[] }>(
          `/api/v1/hotels/${targetHotelId}/tasks?${qs.toString()}`,
        );
        setTasks(res.items);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Failed to load tasks");
      } finally {
        setLoading(false);
      }
    },
    [isDeptStaff],
  );

  useEffect(() => {
    if (!hotelId) {
      setLoading(false);
      return;
    }
    setLoading(true);
    void loadTasks(hotelId, deptFilter, statusFilter);
  }, [deptFilter, hotelId, loadTasks, statusFilter]);

  const syncTasks = useCallback(async () => {
    if (hotelId) {
      await loadTasks(hotelId, deptFilter, statusFilter);
    }
  }, [deptFilter, hotelId, loadTasks, statusFilter]);

  const realtimeStatus = useRealtimeSync({
    path: hotelId ? `/api/v1/ws/hotels/${hotelId}` : null,
    token: getStoredToken(),
    enabled: Boolean(hotelId),
    onSync: syncTasks,
  });

  async function handleAssign(taskId: string) {
    if (!hotelId) return;
    setError(null);
    try {
      const updated = await apiFetch<StaffTask>(
        `/api/v1/hotels/${hotelId}/tasks/${taskId}/assign`,
        { method: "POST", body: JSON.stringify({}) },
      );
      setTasks((prev) => prev.map((t) => (t.id === taskId ? updated : t)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not assign task");
    }
  }

  async function handleTransition(
    taskId: string,
    targetStatus: "in_progress" | "completed",
  ) {
    if (!hotelId) return;
    setError(null);
    try {
      const updated = await apiFetch<StaffTask>(
        `/api/v1/hotels/${hotelId}/tasks/${taskId}/transition`,
        {
          method: "POST",
          body: JSON.stringify({ target_status: targetStatus }),
        },
      );
      setTasks((prev) => prev.map((t) => (t.id === taskId ? updated : t)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update task");
    }
  }

  const pageMeta =
    activeRole === "housekeeping"
      ? {
          title: "Housekeeping Queue",
          subtitle:
            "Cleaning requests, room turnovers, and guest linen deliveries.",
        }
      : activeRole === "maintenance"
        ? {
            title: "Maintenance Queue",
            subtitle:
              "Guest repair tickets, HVAC/plumbing complaints, and SLA resolution.",
          }
        : {
            title: "Housekeeping & Maintenance Tasks",
            subtitle:
              "Department task queues, assignment controls, and real-time SLA updates.",
          };

  const counts = useMemo(() => {
    const open = tasks.filter((t) => t.status !== "completed");
    return {
      open: open.length,
      overdue: open.filter((t) => Date.parse(t.due_at) < now).length,
      completed: tasks.filter((t) => t.status === "completed").length,
    };
  }, [now, tasks]);

  const visibleTasks = tasks.filter((t) => {
    if (urgency !== "all" && t.status === "completed") return false;
    if (urgency === "overdue" && Date.parse(t.due_at) >= now) return false;
    if (urgency === "escalated" && !t.escalated_at) return false;
    const q = search.trim().toLowerCase();
    if (!q) return true;
    return (
      t.room_number.toLowerCase().includes(q) ||
      t.title.toLowerCase().includes(q)
    );
  }).sort((a, b) => (
    Number(a.status === "completed") - Number(b.status === "completed") ||
    Number(Boolean(b.escalated_at)) - Number(Boolean(a.escalated_at)) ||
    Date.parse(a.due_at) - Date.parse(b.due_at)
  ));

  return (
    <AuthenticatedShell
      title={pageMeta.title}
      subtitle={pageMeta.subtitle}
      allowedRoles={[
        "owner",
        "manager",
        "reception",
        "housekeeping",
        "maintenance",
      ]}
      actions={
        <div className="flex items-center gap-2">
          {realtimeStatus !== "idle" && (
            <Badge variant={realtimeStatus === "live" ? "success" : "neutral"}>
              Sync: {realtimeStatus}
            </Badge>
          )}
          {(activeRole === "housekeeping" ||
            activeRole === "manager" ||
            activeRole === "owner") && (
            <Link
              href="/owner/rooms"
              className="inline-flex h-8 items-center rounded-lg border border-border-warm bg-surface px-3 text-xs font-medium text-ink hover:bg-ivory"
            >
              Rooms Readiness
            </Link>
          )}
        </div>
      }
    >
      <div className="space-y-5">
        {error && (
          <ErrorBanner
            message={error}
            onRetry={() => void loadTasks(hotelId, deptFilter, statusFilter)}
          />
        )}

        <section className="grid grid-cols-3 gap-3">
          <Card className="p-4">
            <p className="text-xs text-ink-muted">Open Tasks</p>
            <p className="mt-1 text-xl font-semibold text-ink">{counts.open}</p>
          </Card>
          <Card className="p-4">
            <p className="text-xs text-ink-muted">Overdue SLA</p>
            <p className="mt-1 text-xl font-semibold text-red-700">
              {counts.overdue}
            </p>
          </Card>
          <Card className="p-4">
            <p className="text-xs text-ink-muted">Completed</p>
            <p className="mt-1 text-xl font-semibold text-emerald-800">
              {counts.completed}
            </p>
          </Card>
        </section>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2">
            {!isDeptStaff && (
              <select
                aria-label="Department filter"
                value={deptFilter}
                onChange={(e) => setDeptFilter(e.target.value)}
                className="h-9 rounded-lg border border-border-warm bg-surface px-3 text-xs font-medium text-ink"
              >
                <option value="">All departments</option>
                <option value="housekeeping">Housekeeping</option>
                <option value="maintenance">Maintenance</option>
              </select>
            )}

            <div className="flex flex-wrap gap-1.5">
              {[
                { value: "", label: "All" },
                { value: "pending", label: "Pending" },
                { value: "assigned", label: "Assigned" },
                { value: "in_progress", label: "In Progress" },
                { value: "completed", label: "Completed" },
              ].map((tab) => (
                <button
                  key={tab.label}
                  type="button"
                  aria-pressed={statusFilter === tab.value}
                  onClick={() => setStatusFilter(tab.value)}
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
          </div>

          <div className="flex w-full flex-wrap gap-2 sm:w-auto">
            <select aria-label="Task urgency" value={urgency} onChange={(event) => setUrgency(event.target.value)} className="h-9 rounded-control border border-border-warm bg-surface px-2 text-xs">
              <option value="all">All urgency levels</option>
              <option value="overdue">Overdue</option>
              <option value="escalated">Escalated</option>
            </select>
            <input type="search" aria-label="Find a task" placeholder="Search room or request…" value={search}
              onChange={(e) => setSearch(e.target.value)} className="h-9 min-w-0 grow rounded-control border border-border-warm bg-surface px-3 text-xs sm:w-48" />
          </div>
        </div>

        {loading ? (
          <div className="space-y-3">
            <Skeleton className="h-24 w-full" />
            <Skeleton className="h-24 w-full" />
          </div>
        ) : visibleTasks.length === 0 ? (
          <EmptyState
            icon={<IconClipboardList className="h-5 w-5" />}
            title="No tasks match the current filters"
            description="New housekeeping or maintenance requests appear automatically when submitted."
          />
        ) : (
          <div className="grid gap-3 md:grid-cols-2">
            {visibleTasks.map((task) => {
              const isOverdue =
                task.status !== "completed" &&
                Date.parse(task.due_at) < now;
              return (
                <Card key={task.id} className="flex flex-col justify-between p-4">
                  <div>
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-base font-semibold text-ink">
                          Room {task.room_number}
                        </span>
                        {!isDeptStaff && <Badge variant="neutral">{task.department}</Badge>}
                        <Badge variant={taskStatusBadge(task.status)}>
                          {task.status.replaceAll("_", " ")}
                        </Badge>
                        {isOverdue && <Badge variant="danger">Overdue</Badge>}
                        {task.escalated_at && task.status !== "completed" && <Badge variant="warning">Escalated</Badge>}
                      </div>
                      <span className="text-xs text-ink-muted">
                        {task.assigned_membership_id ? "Assigned" : "Unassigned"}
                      </span>
                    </div>
                    <p className="mt-2 text-sm text-ink">{task.title}</p>
                    <p className="mt-1 text-xs text-ink-muted">
                      Due: <time dateTime={task.due_at}>{new Date(task.due_at).toLocaleString("en-IN", { timeZone: activeMembership?.hotel_timezone })}</time>
                    </p>
                  </div>

                  {canOperate && task.status !== "completed" && (
                    <div className="mt-4 flex flex-wrap gap-2 border-t border-border-warm pt-3">
                      {task.status === "pending" && (
                        <Button
                          type="button"
                          size="sm"
                          onClick={() => handleAssign(task.id)}
                        >
                          {isDeptStaff ? "Claim task" : "Auto-assign"}
                        </Button>
                      )}
                      {task.status === "assigned" && (
                        <Button
                          type="button"
                          size="sm"
                          onClick={() =>
                            handleTransition(task.id, "in_progress")
                          }
                        >
                          {activeRole === "housekeeping" ? "Start cleaning or service" : activeRole === "maintenance" ? "Start repair" : "Accept & start"}
                        </Button>
                      )}
                      {task.status === "in_progress" && (
                        <Button
                          type="button"
                          size="sm"
                          variant="accent"
                          onClick={() => handleTransition(task.id, "completed")}
                        >
                          {activeRole === "maintenance" ? "Resolve issue" : "Mark completed"}
                        </Button>
                      )}
                    </div>
                  )}
                </Card>
              );
            })}
          </div>
        )}
      </div>
    </AuthenticatedShell>
  );
}
