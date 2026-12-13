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

interface Hotel {
  id: string;
  name: string;
  role: string;
}

interface LowStockItem {
  id: string;
  name: string;
  unit: string;
  quantity: string;
  reorder_threshold: string;
}

interface AnalyticsData {
  currency: string;
  start_date: string;
  end_date: string;
  window_nights: number;
  revenue_recognition_policy: string;
  total_rooms: number;
  sellable_rooms: number;
  sellable_room_nights: number;
  occupied_room_nights: number;
  sold_room_nights: number;
  cancelled_bookings_excluded: number;
  room_revenue_paise: number;
  room_service_revenue_paise: number;
  collected_payments_paise: number;
  occupancy_rate: number | null;
  adr_paise: number | null;
  revpar_paise: number | null;
  total_tasks: number;
  completed_tasks: number;
  avg_task_response_seconds: number | null;
  avg_task_completion_seconds: number | null;
  feedback_count: number;
  average_rating: number | null;
  low_stock_count: number;
  low_stock_items: LowStockItem[];
}

interface FeedbackItem {
  id: string;
  room_number: string;
  guest_name: string;
  rating: number;
  comment: string | null;
  created_at: string;
}

interface AgentRunItem {
  id: string;
  actor_scope: string;
  status: string;
  model: string;
  latency_ms: number;
  user_message_redacted: string;
  actions: { action_id: string; tool: string; status: string }[];
  created_at: string;
}

interface EvalReportSummary {
  available: boolean;
  generated_at_utc?: string;
  total_scenarios?: number;
  dev_scenarios?: number;
  heldout_scenarios?: number;
  versions?: {
    prompt_version: string;
    embedding_model_version: string;
    routed_agent_model: string;
  };
  rag_comparison?: Record<
    string,
    {
      recall_at_5: number | null;
      answerability_accuracy: number | null;
      mean_groundedness: number | null;
      mean_latency_ms: number;
    }
  >;
  agent_comparison?: Record<
    string,
    {
      tool_accuracy: number | null;
      exact_argument_accuracy: number | null;
      verified_db_completion_rate: number | null;
      unauthorized_rejection_rate: number | null;
      mean_latency_ms: number;
    }
  >;
}

function isoToday(): string {
  return new Date().toISOString().slice(0, 10);
}

function isoDaysAgo(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() - days);
  return d.toISOString().slice(0, 10);
}

export default function OwnerAnalyticsPage() {
  const router = useRouter();
  const [hotels, setHotels] = useState<Hotel[]>([]);
  const [selectedHotelId, setSelectedHotelId] = useState("");
  const [startDate, setStartDate] = useState(() => isoDaysAgo(6));
  const [endDate, setEndDate] = useState(() => isoToday());
  const [metrics, setMetrics] = useState<AnalyticsData | null>(null);
  const [feedbackItems, setFeedbackItems] = useState<FeedbackItem[]>([]);
  const [agentRuns, setAgentRuns] = useState<AgentRunItem[]>([]);
  const [evalReport, setEvalReport] = useState<EvalReportSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadAnalytics = useCallback(
    async (hotelId: string, start: string, end: string) => {
      const [m, fb, runs, ev] = await Promise.all([
        apiFetch<AnalyticsData>(
          `/api/v1/hotels/${hotelId}/analytics?start_date=${encodeURIComponent(start)}&end_date=${encodeURIComponent(end)}`,
        ),
        apiFetch<{ items: FeedbackItem[] }>(
          `/api/v1/hotels/${hotelId}/feedback?limit=25`,
        ),
        apiFetch<{ items: AgentRunItem[] }>(
          `/api/v1/hotels/${hotelId}/agent-runs?limit=20`,
        ),
        apiFetch<EvalReportSummary>(
          `/api/v1/hotels/${hotelId}/evaluation-report`,
        ).catch(() => null),
      ]);
      setMetrics(m);
      setFeedbackItems(fb.items);
      setAgentRuns(runs.items);
      setEvalReport(ev);
    },
    [],
  );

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
        const ownerHotels = res.items.filter((h) => h.role === "owner");
        setHotels(ownerHotels);
        if (ownerHotels.length > 0) {
          const first = ownerHotels[0];
          setSelectedHotelId(first.id);
          await loadAnalytics(first.id, startDate, endDate);
        }
      } catch (err) {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 401) {
          clearStoredToken();
          router.replace("/login");
          return;
        }
        setError(
          err instanceof Error ? err.message : "Failed to load analytics",
        );
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    init();
    return () => {
      cancelled = true;
    };
  }, [endDate, loadAnalytics, router, startDate]);

  async function handleFilterSubmit(e: FormEvent) {
    e.preventDefault();
    if (!selectedHotelId) return;
    setError(null);
    setLoading(true);
    try {
      await loadAnalytics(selectedHotelId, startDate, endDate);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Analytics fetch failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="mx-auto max-w-5xl space-y-6 px-6 py-10">
      <header className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-200 pb-4">
        <div>
          <Link
            href="/"
            className="text-xs font-medium text-slate-600 hover:text-slate-900"
          >
            ← StayOS Home
          </Link>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight">
            Owner KPI &amp; Analytics
          </h1>
        </div>
        <Link
          href="/owner/inventory"
          className="rounded-md border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
        >
          Inventory &amp; Audit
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

      <form
        onSubmit={handleFilterSubmit}
        className="flex flex-wrap items-end gap-3 rounded-lg border border-slate-200 bg-white p-4"
      >
        {hotels.length > 0 && (
          <div>
            <label className="block text-xs font-medium text-slate-700">
              Hotel
            </label>
            <select
              value={selectedHotelId}
              onChange={(e) => setSelectedHotelId(e.target.value)}
              className="mt-1 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
            >
              {hotels.map((h) => (
                <option key={h.id} value={h.id}>
                  {h.name}
                </option>
              ))}
            </select>
          </div>
        )}
        <div>
          <label
            htmlFor="analytics-start"
            className="block text-xs font-medium text-slate-700"
          >
            Start date
          </label>
          <input
            id="analytics-start"
            type="date"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
            className="mt-1 rounded-md border border-slate-300 px-3 py-1.5 text-sm"
          />
        </div>
        <div>
          <label
            htmlFor="analytics-end"
            className="block text-xs font-medium text-slate-700"
          >
            End date
          </label>
          <input
            id="analytics-end"
            type="date"
            value={endDate}
            onChange={(e) => setEndDate(e.target.value)}
            className="mt-1 rounded-md border border-slate-300 px-3 py-1.5 text-sm"
          />
        </div>
        <button
          type="submit"
          className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
        >
          Refresh KPIs
        </button>
      </form>

      {loading ? (
        <p className="text-sm text-slate-500">Loading analytics...</p>
      ) : hotels.length === 0 ? (
        <p className="text-sm text-slate-500">
          Owner access is required to view property KPIs.
        </p>
      ) : metrics ? (
        <>
          <section className="grid gap-4 sm:grid-cols-3">
            <div className="rounded-lg border border-slate-200 bg-white p-4">
              <p className="text-xs font-medium text-slate-500">Occupancy</p>
              <p className="mt-1 text-2xl font-semibold">
                {metrics.occupancy_rate !== null
                  ? `${(metrics.occupancy_rate * 100).toFixed(1)}%`
                  : "—"}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                {metrics.occupied_room_nights} / {metrics.sellable_room_nights}{" "}
                room-nights
              </p>
            </div>
            <div className="rounded-lg border border-slate-200 bg-white p-4">
              <p className="text-xs font-medium text-slate-500">ADR</p>
              <p className="mt-1 text-2xl font-semibold">
                {metrics.adr_paise !== null
                  ? `₹${(metrics.adr_paise / 100).toFixed(0)}`
                  : "—"}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Room revenue: ₹{(metrics.room_revenue_paise / 100).toFixed(0)}
              </p>
            </div>
            <div className="rounded-lg border border-slate-200 bg-white p-4">
              <p className="text-xs font-medium text-slate-500">RevPAR</p>
              <p className="mt-1 text-2xl font-semibold">
                {metrics.revpar_paise !== null
                  ? `₹${(metrics.revpar_paise / 100).toFixed(0)}`
                  : "—"}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                {metrics.cancelled_bookings_excluded} cancelled booking(s)
                excluded
              </p>
            </div>
          </section>

          <section className="grid gap-4 sm:grid-cols-3">
            <div className="rounded-lg border border-slate-200 bg-white p-4">
              <p className="text-xs font-medium text-slate-500">
                Operations Tasks
              </p>
              <p className="mt-1 text-lg font-semibold">
                {metrics.completed_tasks} / {metrics.total_tasks} completed
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Avg response:{" "}
                {metrics.avg_task_response_seconds !== null
                  ? `${Math.round(metrics.avg_task_response_seconds)}s`
                  : "—"}{" "}
                · Completion:{" "}
                {metrics.avg_task_completion_seconds !== null
                  ? `${Math.round(metrics.avg_task_completion_seconds)}s`
                  : "—"}
              </p>
            </div>
            <div className="rounded-lg border border-slate-200 bg-white p-4">
              <p className="text-xs font-medium text-slate-500">
                Guest Rating
              </p>
              <p className="mt-1 text-lg font-semibold">
                {metrics.average_rating !== null
                  ? `${metrics.average_rating} / 5`
                  : "—"}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                {metrics.feedback_count} response(s) in range
              </p>
            </div>
            <div className="rounded-lg border border-slate-200 bg-white p-4">
              <p className="text-xs font-medium text-slate-500">
                F&amp;B &amp; Low Stock
              </p>
              <p className="mt-1 text-lg font-semibold">
                ₹{(metrics.room_service_revenue_paise / 100).toFixed(0)} delivered
              </p>
              <p className="mt-1 text-xs text-slate-500">
                {metrics.low_stock_count} low-stock item(s)
              </p>
            </div>
          </section>

          <p className="text-xs text-slate-500">
            Policy: {metrics.revenue_recognition_policy}
          </p>

          <section className="grid gap-4 sm:grid-cols-2">
            <div className="rounded-lg border border-slate-200 bg-white p-5">
              <h2 className="text-base font-semibold">Low Stock Alerts</h2>
              {metrics.low_stock_items.length === 0 ? (
                <p className="mt-2 text-sm text-slate-500">
                  All inventory items above reorder threshold.
                </p>
              ) : (
                <ul className="mt-2 divide-y divide-slate-200 text-sm">
                  {metrics.low_stock_items.map((item) => (
                    <li key={item.id} className="flex justify-between py-2">
                      <span>{item.name}</span>
                      <span className="font-medium text-amber-800">
                        {item.quantity} / {item.reorder_threshold} {item.unit}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="rounded-lg border border-slate-200 bg-white p-5">
              <h2 className="text-base font-semibold">Recent Guest Feedback</h2>
              {feedbackItems.length === 0 ? (
                <p className="mt-2 text-sm text-slate-500">
                  No guest feedback submitted yet.
                </p>
              ) : (
                <ul className="mt-2 divide-y divide-slate-200 text-sm">
                  {feedbackItems.map((fb) => (
                    <li key={fb.id} className="py-2">
                      <div className="flex justify-between font-medium">
                        <span>
                          {fb.guest_name} · Room {fb.room_number}
                        </span>
                        <span>{fb.rating} / 5</span>
                      </div>
                      {fb.comment && (
                        <p className="mt-0.5 text-xs text-slate-600">
                          {fb.comment}
                        </p>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </section>

          <section className="rounded-lg border border-slate-200 bg-white p-5">
            <h2 className="text-base font-semibold">AI Concierge Trace History</h2>
            {agentRuns.length === 0 ? (
              <p className="mt-2 text-sm text-slate-500">
                No assistant runs recorded yet.
              </p>
            ) : (
              <ul className="mt-2 divide-y divide-slate-200 text-xs">
                {agentRuns.map((run) => (
                  <li key={run.id} className="space-y-1 py-2">
                    <div className="flex flex-wrap justify-between gap-2 font-medium">
                      <span>
                        [{run.actor_scope}] {run.status} · {run.model} ({run.latency_ms}ms)
                      </span>
                      <span className="text-slate-400">
                        {new Date(run.created_at).toLocaleString()}
                      </span>
                    </div>
                    <p className="text-slate-600">{run.user_message_redacted}</p>
                    {run.actions.length > 0 && (
                      <p className="text-slate-500">
                        Tools:{" "}
                        {run.actions
                          .map((a) => `${a.tool}:${a.status}`)
                          .join(", ")}
                      </p>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </section>

          {evalReport?.available && (
            <section className="space-y-3 rounded-lg border border-slate-200 bg-white p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-base font-semibold">
                  Regression Evaluation Report
                </h2>
                <span className="text-xs text-slate-500">
                  {evalReport.total_scenarios} scenarios (
                  {evalReport.dev_scenarios} dev / {evalReport.heldout_scenarios}{" "}
                  held-out) · {evalReport.versions?.prompt_version}
                </span>
              </div>
              {evalReport.rag_comparison && (
                <div className="text-xs">
                  <p className="font-medium text-slate-700">RAG Ablation</p>
                  <ul className="mt-1 space-y-1 text-slate-600">
                    {Object.entries(evalReport.rag_comparison).map(([k, v]) => (
                      <li key={k}>
                        {k}: Recall@5={v.recall_at_5 ?? "—"}, Answerability=
                        {v.answerability_accuracy ?? "—"}, Groundedness=
                        {v.mean_groundedness ?? "—"}, Avg={v.mean_latency_ms}ms
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              {evalReport.agent_comparison && (
                <div className="text-xs">
                  <p className="font-medium text-slate-700">Agent Ablation</p>
                  <ul className="mt-1 space-y-1 text-slate-600">
                    {Object.entries(evalReport.agent_comparison).map(
                      ([k, v]) => (
                        <li key={k}>
                          {k}: ToolAcc={v.tool_accuracy ?? "—"}, ArgAcc=
                          {v.exact_argument_accuracy ?? "—"}, DBCompletion=
                          {v.verified_db_completion_rate ?? "—"}, UnauthRej=
                          {v.unauthorized_rejection_rate ?? "—"}, Avg=
                          {v.mean_latency_ms}ms
                        </li>
                      ),
                    )}
                  </ul>
                </div>
              )}
            </section>
          )}
        </>
      ) : null}
    </main>
  );
}
