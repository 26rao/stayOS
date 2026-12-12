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

interface StaffTask {
  id: string;
  room_number: string;
  assigned_membership_id: string | null;
  department: "housekeeping" | "maintenance";
  title: string;
  status: "pending" | "assigned" | "in_progress" | "completed";
  due_at: string;
}

export default function StaffTasksPage() {
  const router = useRouter();
  const [hotels, setHotels] = useState<Hotel[]>([]);
  const [selectedHotelId, setSelectedHotelId] = useState("");
  const [tasks, setTasks] = useState<StaffTask[]>([]);
  const [deptFilter, setDeptFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const selectedHotel = hotels.find((h) => h.id === selectedHotelId) ?? null;
  const isDeptStaff = ["housekeeping", "maintenance"].includes(
    selectedHotel?.role ?? "",
  );
  const canOperate = [
    "owner",
    "reception",
    "housekeeping",
    "maintenance",
  ].includes(selectedHotel?.role ?? "");

  const loadTasks = useCallback(
    async (hotelId: string, dept: string, status: string) => {
      const qs = new URLSearchParams({ limit: "100" });
      if (dept) qs.set("department", dept);
      if (status) qs.set("status", status);
      const res = await apiFetch<{ items: StaffTask[] }>(
        `/api/v1/hotels/${hotelId}/tasks?${qs.toString()}`,
      );
      setTasks(res.items);
    },
    [],
  );

  const syncTasks = useCallback(async () => {
    if (selectedHotelId) {
      await loadTasks(selectedHotelId, deptFilter, statusFilter);
    }
  }, [deptFilter, loadTasks, selectedHotelId, statusFilter]);

  const realtimeStatus = useRealtimeSync({
    path: selectedHotelId ? `/api/v1/ws/hotels/${selectedHotelId}` : null,
    token: getStoredToken(),
    enabled: Boolean(selectedHotelId),
    onSync: syncTasks,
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
          const first = res.items[0];
          setSelectedHotelId(first.id);
          await loadTasks(first.id, "", "");
        }
      } catch (err) {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 401) {
          clearStoredToken();
          router.replace("/login");
          return;
        }
        setError(err instanceof Error ? err.message : "Failed to load tasks");
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    init();
    return () => {
      cancelled = true;
    };
  }, [loadTasks, router]);

  async function handleFilter(hotelId: string, dept: string, status: string) {
    setSelectedHotelId(hotelId);
    setDeptFilter(dept);
    setStatusFilter(status);
    setLoading(true);
    setError(null);
    try {
      await loadTasks(hotelId, dept, status);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load tasks");
    } finally {
      setLoading(false);
    }
  }

  async function handleAssign(taskId: string) {
    if (!selectedHotelId) return;
    setError(null);
    try {
      const updated = await apiFetch<StaffTask>(
        `/api/v1/hotels/${selectedHotelId}/tasks/${taskId}/assign`,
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
    if (!selectedHotelId) return;
    setError(null);
    try {
      const updated = await apiFetch<StaffTask>(
        `/api/v1/hotels/${selectedHotelId}/tasks/${taskId}/transition`,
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
            Housekeeping &amp; Maintenance Tasks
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
        <p className="mt-8 text-sm text-slate-500">Loading task board...</p>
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
              onChange={(e) =>
                handleFilter(e.target.value, deptFilter, statusFilter)
              }
              className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
            >
              {hotels.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.name} ({h.role})
                </option>
              ))}
            </select>

            {!isDeptStaff && (
              <select
                aria-label="Department filter"
                value={deptFilter}
                onChange={(e) =>
                  handleFilter(selectedHotelId, e.target.value, statusFilter)
                }
                className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
              >
                <option value="">All departments</option>
                <option value="housekeeping">housekeeping</option>
                <option value="maintenance">maintenance</option>
              </select>
            )}

            <select
              aria-label="Task status filter"
              value={statusFilter}
              onChange={(e) =>
                handleFilter(selectedHotelId, deptFilter, e.target.value)
              }
              className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
            >
              <option value="">All statuses</option>
              <option value="pending">pending</option>
              <option value="assigned">assigned</option>
              <option value="in_progress">in_progress</option>
              <option value="completed">completed</option>
            </select>
          </div>

          {tasks.length === 0 ? (
            <p className="rounded-lg border border-slate-200 bg-white p-6 text-sm text-slate-600">
              No tasks match the current filters.
            </p>
          ) : (
            <ul className="space-y-3">
              {tasks.map((task) => (
                <li
                  key={task.id}
                  className="rounded-lg border border-slate-200 bg-white p-4 text-sm"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <span className="font-semibold">
                        Room {task.room_number}
                      </span>{" "}
                      · <span className="capitalize">{task.department}</span> ·{" "}
                      <span className="font-medium uppercase">
                        {task.status}
                      </span>
                    </div>
                    <span className="text-xs text-slate-500">
                      {task.assigned_membership_id ? "Assigned" : "Unassigned"}
                    </span>
                  </div>
                  <p className="mt-1 text-slate-700">{task.title}</p>
                  {canOperate && task.status !== "completed" && (
                    <div className="mt-3 flex flex-wrap gap-2">
                      {task.status === "pending" && (
                        <button
                          type="button"
                          onClick={() => handleAssign(task.id)}
                          className="rounded bg-slate-900 px-3 py-1 text-xs font-medium text-white hover:bg-slate-800"
                        >
                          {isDeptStaff ? "Claim task" : "Auto-assign"}
                        </button>
                      )}
                      {task.status === "assigned" && (
                        <button
                          type="button"
                          onClick={() =>
                            handleTransition(task.id, "in_progress")
                          }
                          className="rounded bg-slate-900 px-3 py-1 text-xs font-medium text-white hover:bg-slate-800"
                        >
                          Accept &amp; start
                        </button>
                      )}
                      {task.status === "in_progress" && (
                        <button
                          type="button"
                          onClick={() => handleTransition(task.id, "completed")}
                          className="rounded bg-emerald-700 px-3 py-1 text-xs font-medium text-white hover:bg-emerald-600"
                        >
                          Mark completed
                        </button>
                      )}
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
