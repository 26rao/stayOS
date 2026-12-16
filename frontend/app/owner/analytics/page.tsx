"use client";

import Link from "next/link";
import { FormEvent, useCallback, useEffect, useState } from "react";

import { AuthenticatedShell } from "@/components/shell/AuthenticatedShell";
import { BookingTrend, type BookingPoint } from "@/components/ui/BookingTrend";
import {
  IconAlertTriangle,
  IconBarChart,
  IconBed,
  IconSparkles,
} from "@/components/ui/icons";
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
  booking_trend?: BookingPoint[];
  department_performance?: { department: string; tasks: number; completed: number; avg_response_seconds: number | null }[];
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

function formatInr(paise: number | null | undefined): string {
  if (paise === null || paise === undefined) return "—";
  return `₹${Math.round(paise / 100).toLocaleString("en-IN")}`;
}

function formatSeconds(sec: number | null | undefined): string {
  if (sec === null || sec === undefined) return "—";
  if (sec < 60) return `${Math.round(sec)}s`;
  return `${(sec / 60).toFixed(1)}m`;
}

export default function OwnerAnalyticsPage() {
  const { activeMembership, activeRole } = useAuth();
  const [startDate, setStartDate] = useState(() => isoDaysAgo(6));
  const [endDate, setEndDate] = useState(() => isoToday());
  const [metrics, setMetrics] = useState<AnalyticsData | null>(null);
  const [feedbackItems, setFeedbackItems] = useState<FeedbackItem[]>([]);
  const [agentRuns, setAgentRuns] = useState<AgentRunItem[]>([]);
  const [evalReport, setEvalReport] = useState<EvalReportSummary | null>(null);
  const [showGovernance, setShowGovernance] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const hotelId =
    activeRole === "owner" ? activeMembership?.hotel_id ?? "" : "";

  const loadAnalytics = useCallback(
    async (targetHotelId: string, start: string, end: string) => {
      if (!targetHotelId) return;
      setLoading(true);
      setError(null);
      try {
        const [m, fb, runs, ev] = await Promise.all([
          apiFetch<AnalyticsData>(
            `/api/v1/hotels/${targetHotelId}/analytics?start_date=${encodeURIComponent(start)}&end_date=${encodeURIComponent(end)}`,
          ),
          apiFetch<{ items: FeedbackItem[] }>(
            `/api/v1/hotels/${targetHotelId}/feedback?limit=25`,
          ),
          apiFetch<{ items: AgentRunItem[] }>(
            `/api/v1/hotels/${targetHotelId}/agent-runs?limit=15`,
          ),
          apiFetch<EvalReportSummary>(
            `/api/v1/hotels/${targetHotelId}/evaluation-report`,
          ).catch(() => null),
        ]);
        setMetrics(m);
        setFeedbackItems(fb.items);
        setAgentRuns(runs.items);
        setEvalReport(ev);
      } catch (err) {
        setError(
          err instanceof Error ? err.message : "Failed to load executive KPIs",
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
    void loadAnalytics(hotelId, startDate, endDate);
  }, [endDate, hotelId, loadAnalytics, startDate]);

  async function handleFilterSubmit(e: FormEvent) {
    e.preventDefault();
    if (!hotelId) return;
    await loadAnalytics(hotelId, startDate, endDate);
  }

  function applyPreset(days: number) {
    const end = isoToday();
    const start = isoDaysAgo(days - 1);
    setStartDate(start);
    setEndDate(end);
  }

  const totalRevenuePaise = metrics
    ? metrics.room_revenue_paise + metrics.room_service_revenue_paise
    : 0;
  const maxRevenueBar = Math.max(
    1,
    metrics?.room_revenue_paise ?? 0,
    metrics?.room_service_revenue_paise ?? 0,
    metrics?.collected_payments_paise ?? 0,
  );
  const taskCompletionPct =
    metrics && metrics.total_tasks > 0
      ? Math.round((metrics.completed_tasks / metrics.total_tasks) * 100)
      : 0;
  const occupancyPct =
    metrics && metrics.occupancy_rate !== null
      ? Math.round(metrics.occupancy_rate * 1000) / 10
      : null;

  return (
    <AuthenticatedShell
      title="Executive Overview"
      subtitle="Insights-first revenue, occupancy, operational response times, and inventory risk from live transactions."
      allowedRoles={["owner"]}
      actions={
        <div className="flex items-center gap-2">
          <Link
            href="/owner/inventory"
            className="inline-flex h-8 items-center rounded-lg border border-border-warm bg-surface px-3 text-xs font-medium text-ink hover:bg-ivory"
          >
            Inventory
          </Link>
          <Link
            href="/owner/knowledge"
            className="inline-flex h-8 items-center rounded-lg bg-forest px-3 text-xs font-medium text-white hover:bg-forest-hover"
          >
            AI Knowledge
          </Link>
        </div>
      }
    >
      <div className="space-y-6">
        {/* Date Filter Bar */}
        <Card className="p-4">
          <form
            onSubmit={handleFilterSubmit}
            className="flex flex-wrap items-end justify-between gap-4"
          >
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-medium text-ink-muted">
                Quick range:
              </span>
              {[
                { label: "7 Days", days: 7 },
                { label: "14 Days", days: 14 },
                { label: "30 Days", days: 30 },
              ].map((preset) => (
                <button
                  key={preset.days}
                  type="button"
                  onClick={() => applyPreset(preset.days)}
                  className="rounded-lg border border-border-warm bg-ivory px-2.5 py-1 text-xs font-medium text-ink hover:border-forest/40 cursor-pointer"
                >
                  {preset.label}
                </button>
              ))}
            </div>

            <div className="flex flex-wrap items-end gap-3">
              <div>
                <label
                  htmlFor="analytics-start"
                  className="block text-[11px] font-medium text-ink-muted"
                >
                  Start date
                </label>
                <input
                  id="analytics-start"
                  type="date"
                  value={startDate}
                  onChange={(e) => setStartDate(e.target.value)}
                  className="mt-1 h-9 rounded-lg border border-border-warm bg-surface px-3 text-xs text-ink"
                />
              </div>
              <div>
                <label
                  htmlFor="analytics-end"
                  className="block text-[11px] font-medium text-ink-muted"
                >
                  End date
                </label>
                <input
                  id="analytics-end"
                  type="date"
                  value={endDate}
                  onChange={(e) => setEndDate(e.target.value)}
                  className="mt-1 h-9 rounded-lg border border-border-warm bg-surface px-3 text-xs text-ink"
                />
              </div>
              <Button type="submit" size="sm" disabled={loading}>
                {loading ? "Refreshing..." : "Refresh KPIs"}
              </Button>
            </div>
          </form>
        </Card>

        {error && (
          <ErrorBanner
            message={error}
            onRetry={() => void loadAnalytics(hotelId, startDate, endDate)}
          />
        )}

        {loading ? (
          <div className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <Skeleton className="h-28 w-full" />
              <Skeleton className="h-28 w-full" />
              <Skeleton className="h-28 w-full" />
              <Skeleton className="h-28 w-full" />
            </div>
            <div className="grid gap-4 lg:grid-cols-2">
              <Skeleton className="h-56 w-full" />
              <Skeleton className="h-56 w-full" />
            </div>
          </div>
        ) : metrics ? (
          <>
            {/* Top 4 Executive KPI Cards */}
            <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <Card className="p-5">
                <p className="text-xs font-medium text-ink-muted">
                  Recognized Revenue
                </p>
                <p className="mt-2 text-2xl font-semibold tracking-tight text-ink">
                  {formatInr(totalRevenuePaise)}
                </p>
                <p className="mt-1.5 text-xs text-ink-muted">
                  Collected: {formatInr(metrics.collected_payments_paise)}
                </p>
              </Card>

              <Card className="p-5">
                <div className="flex items-center justify-between">
                  <p className="text-xs font-medium text-ink-muted">
                    Occupancy Rate
                  </p>
                  <Badge variant="forest">
                    {metrics.sellable_rooms}/{metrics.total_rooms} rooms
                  </Badge>
                </div>
                <p className="mt-2 text-2xl font-semibold tracking-tight text-ink">
                  {occupancyPct !== null ? `${occupancyPct.toFixed(1)}%` : "—"}
                </p>
                <p className="mt-1.5 text-xs text-ink-muted">
                  {metrics.occupied_room_nights} / {metrics.sellable_room_nights}{" "}
                  room-nights ({metrics.cancelled_bookings_excluded} cancelled excl.)
                </p>
              </Card>

              <Card className="p-5">
                <p className="text-xs font-medium text-ink-muted">ADR &amp; RevPAR</p>
                <p className="mt-2 text-2xl font-semibold tracking-tight text-ink">
                  {formatInr(metrics.adr_paise)}{" "}
                  <span className="text-xs font-normal text-ink-muted">ADR</span>
                </p>
                <p className="mt-1.5 text-xs text-ink-muted">
                  RevPAR: <strong className="text-ink">{formatInr(metrics.revpar_paise)}</strong>
                </p>
              </Card>

              <Card className="p-5">
                <div className="flex items-center justify-between">
                  <p className="text-xs font-medium text-ink-muted">
                    Guest Satisfaction
                  </p>
                  {metrics.low_stock_count > 0 && (
                    <Badge variant="warning">
                      {metrics.low_stock_count} low stock
                    </Badge>
                  )}
                </div>
                <p className="mt-2 text-2xl font-semibold tracking-tight text-ink">
                  {metrics.average_rating !== null
                    ? `${metrics.average_rating.toFixed(1)} / 5`
                    : "—"}
                </p>
                <p className="mt-1.5 text-xs text-ink-muted">
                  {metrics.feedback_count} rating(s) · Avg SLA response{" "}
                  {formatSeconds(metrics.avg_task_response_seconds)}
                </p>
              </Card>
            </section>

            {/* Real Backend Breakdown Charts */}
            <section className="grid gap-6 lg:grid-cols-2">
              {/* Revenue Breakdown Chart */}
              <Card className="p-6">
                <div className="flex items-center justify-between">
                  <div>
                    <h2 className="text-base font-semibold text-ink">
                      Revenue Mix &amp; Collections
                    </h2>
                    <p className="text-xs text-ink-muted">
                      {metrics.revenue_recognition_policy}
                    </p>
                  </div>
                  <IconBarChart className="h-5 w-5 text-forest" />
                </div>

                <div className="mt-5 space-y-4">
                  {[
                    {
                      label: "Room Revenue",
                      value: metrics.room_revenue_paise,
                      color: "bg-forest",
                    },
                    {
                      label: "In-Room Dining & F&B",
                      value: metrics.room_service_revenue_paise,
                      color: "bg-gold",
                    },
                    {
                      label: "Captured Payments",
                      value: metrics.collected_payments_paise,
                      color: "bg-emerald-700",
                    },
                  ].map((row) => {
                    const widthPct = Math.max(
                      4,
                      Math.round((row.value / maxRevenueBar) * 100),
                    );
                    return (
                      <div key={row.label} className="space-y-1.5">
                        <div className="flex justify-between text-xs font-medium">
                          <span className="text-ink-muted">{row.label}</span>
                          <span className="text-ink">{formatInr(row.value)}</span>
                        </div>
                        <div className="h-2.5 w-full overflow-hidden rounded-full bg-ivory">
                          <div
                            className={`h-full rounded-full ${row.color}`}
                            style={{ width: `${row.value === 0 ? 0 : widthPct}%` }}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
              </Card>

              {/* Operations & Room-Night Utilization Chart */}
              <Card className="p-6">
                <div className="flex items-center justify-between">
                  <div>
                    <h2 className="text-base font-semibold text-ink">
                      Capacity &amp; Operations Execution
                    </h2>
                    <p className="text-xs text-ink-muted">
                      Window: {metrics.window_nights} night(s) ({metrics.start_date}{" "}
                      → {metrics.end_date})
                    </p>
                  </div>
                  <IconBed className="h-5 w-5 text-forest" />
                </div>

                <div className="mt-5 space-y-5">
                  <div className="space-y-1.5">
                    <div className="flex justify-between text-xs font-medium">
                      <span className="text-ink-muted">
                        Room-Night Occupancy
                      </span>
                      <span className="text-ink">
                        {metrics.occupied_room_nights} /{" "}
                        {metrics.sellable_room_nights} room-nights (
                        {occupancyPct ?? 0}%)
                      </span>
                    </div>
                    <div className="h-2.5 w-full overflow-hidden rounded-full bg-ivory">
                      <div
                        className="h-full rounded-full bg-forest"
                        style={{
                          width: `${Math.min(100, occupancyPct ?? 0)}%`,
                        }}
                      />
                    </div>
                  </div>

                  <div className="space-y-1.5">
                    <div className="flex justify-between text-xs font-medium">
                      <span className="text-ink-muted">
                        Department Task Completion
                      </span>
                      <span className="text-ink">
                        {metrics.completed_tasks} / {metrics.total_tasks} (
                        {taskCompletionPct}%)
                      </span>
                    </div>
                    <div className="h-2.5 w-full overflow-hidden rounded-full bg-ivory">
                      <div
                        className="h-full rounded-full bg-gold"
                        style={{ width: `${taskCompletionPct}%` }}
                      />
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-3 pt-1">
                    <div className="rounded-xl border border-border-warm bg-ivory/60 p-3">
                      <p className="text-[11px] text-ink-muted">
                        Avg Task Response
                      </p>
                      <p className="mt-0.5 text-base font-semibold text-ink">
                        {formatSeconds(metrics.avg_task_response_seconds)}
                      </p>
                    </div>
                    <div className="rounded-xl border border-border-warm bg-ivory/60 p-3">
                      <p className="text-[11px] text-ink-muted">
                        Avg Task Resolution
                      </p>
                      <p className="mt-0.5 text-base font-semibold text-ink">
                        {formatSeconds(metrics.avg_task_completion_seconds)}
                      </p>
                    </div>
                  </div>
                </div>
              </Card>
            </section>

            <section className="grid gap-5 xl:grid-cols-[1.2fr_0.8fr]">
              <BookingTrend points={metrics.booking_trend} days={metrics.window_nights} />
              <Card className="min-w-0 p-5 sm:p-6">
                <h2 className="font-semibold text-ink">Department performance</h2>
                <p className="mt-1 text-xs text-ink-muted">Tasks created during the selected period</p>
                {metrics.department_performance?.length ? (
                  <ul className="mt-4 divide-y divide-border-warm">
                    {metrics.department_performance.map((department) => (
                      <li key={department.department} className="flex flex-wrap items-center justify-between gap-2 py-3 text-sm">
                        <span className="font-medium capitalize">{department.department}</span>
                        <span className="text-ink-muted">{department.completed}/{department.tasks} complete · {formatSeconds(department.avg_response_seconds)} response</span>
                      </li>
                    ))}
                  </ul>
                ) : <p className="mt-5 text-sm text-ink-muted">{metrics.department_performance ? "No department tasks in this period." : "Department metrics are unavailable from this server."}</p>}
              </Card>
            </section>

            {/* Operational Alerts & Recent Guest Feedback */}
            <section className="grid gap-6 lg:grid-cols-2">
              <Card className="p-6">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <IconAlertTriangle className="h-4 w-4 text-amber-700" />
                    <h2 className="text-base font-semibold text-ink">
                      Low-Stock Operational Alerts
                    </h2>
                  </div>
                  <Link
                    href="/owner/inventory"
                    className="text-xs font-semibold text-forest hover:underline"
                  >
                    Manage inventory →
                  </Link>
                </div>

                {metrics.low_stock_items.length === 0 ? (
                  <p className="mt-4 text-sm text-ink-muted">
                    All inventory items are currently above reorder thresholds.
                  </p>
                ) : (
                  <ul className="mt-4 divide-y divide-border-warm text-sm">
                    {metrics.low_stock_items.map((item) => (
                      <li
                        key={item.id}
                        className="flex items-center justify-between py-2.5"
                      >
                        <span className="font-medium text-ink">{item.name}</span>
                        <Badge variant="warning">
                          {item.quantity} / {item.reorder_threshold} {item.unit}
                        </Badge>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>

              <Card className="p-6">
                <div className="flex items-center justify-between">
                  <h2 className="text-base font-semibold text-ink">
                    Recent Guest Satisfaction
                  </h2>
                  <Badge variant="neutral">
                    {feedbackItems.length} recent
                  </Badge>
                </div>

                {feedbackItems.length === 0 ? (
                  <p className="mt-4 text-sm text-ink-muted">
                    No post-stay feedback submitted in this window yet.
                  </p>
                ) : (
                  <ul className="mt-4 divide-y divide-border-warm text-sm">
                    {feedbackItems.map((fb) => (
                      <li key={fb.id} className="py-3">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-medium text-ink">
                            Room {fb.room_number} · {fb.guest_name}
                          </span>
                          <Badge variant={fb.rating >= 4 ? "success" : "warning"}>
                            {fb.rating} / 5 ★
                          </Badge>
                        </div>
                        {fb.comment && (
                          <p className="mt-1 text-xs text-ink-muted">
                            {fb.comment}
                          </p>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
            </section>

            {/* AI Governance & Evaluation Drawer (Accessible without cluttering KPIs) */}
            <Card className="p-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-2">
                  <IconSparkles className="h-4 w-4 text-gold" />
                  <div>
                    <h2 className="text-sm font-semibold text-ink">
                      AI Concierge Audit &amp; Evaluation Governance
                    </h2>
                    <p className="text-xs text-ink-muted">
                      {agentRuns.length} recent concierge trace(s)
                      {evalReport?.available
                        ? ` · ${evalReport.total_scenarios} evaluation scenarios`
                        : ""}
                    </p>
                  </div>
                </div>
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  onClick={() => setShowGovernance((s) => !s)}
                >
                  {showGovernance ? "Hide audit details" : "Inspect AI traces"}
                </Button>
              </div>

              {showGovernance && (
                <div className="mt-5 space-y-5 border-t border-border-warm pt-4">
                  <div>
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-ink-muted">
                      Recent AI Concierge Runs
                    </h3>
                    {agentRuns.length === 0 ? (
                      <p className="mt-2 text-xs text-ink-muted">
                        No assistant runs recorded yet.
                      </p>
                    ) : (
                      <ul className="mt-2 divide-y divide-border-warm text-xs">
                        {agentRuns.map((run) => (
                          <li key={run.id} className="space-y-1 py-2.5">
                            <div className="flex flex-wrap justify-between gap-2 font-medium text-ink">
                              <span>
                                [{run.actor_scope}] {run.status} · {run.model} (
                                {run.latency_ms}ms)
                              </span>
                              <span className="text-ink-muted">
                                {new Date(run.created_at).toLocaleString()}
                              </span>
                            </div>
                            <p className="text-ink-muted">
                              {run.user_message_redacted}
                            </p>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>

                  {evalReport?.available && (
                    <div className="border-t border-border-warm pt-4 text-xs">
                      <h3 className="font-semibold uppercase tracking-wider text-ink-muted">
                        Evaluation Benchmarks ({evalReport.versions?.prompt_version})
                      </h3>
                      {evalReport.rag_comparison && (
                        <ul className="mt-2 space-y-1 text-ink-muted">
                          {Object.entries(evalReport.rag_comparison).map(
                            ([k, v]) => (
                              <li key={k}>
                                <strong className="text-ink">{k}:</strong> Recall@5=
                                {v.recall_at_5 ?? "—"}, Answerability=
                                {v.answerability_accuracy ?? "—"}, Groundedness=
                                {v.mean_groundedness ?? "—"}, Avg={v.mean_latency_ms}
                                ms
                              </li>
                            ),
                          )}
                        </ul>
                      )}
                      {evalReport.agent_comparison && (
                        <ul className="mt-2 space-y-1 text-ink-muted">
                          {Object.entries(evalReport.agent_comparison).map(
                            ([k, v]) => (
                              <li key={k}>
                                <strong className="text-ink">{k}:</strong> ToolAcc=
                                {v.tool_accuracy ?? "—"}, ArgAcc=
                                {v.exact_argument_accuracy ?? "—"}, DBCompletion=
                                {v.verified_db_completion_rate ?? "—"}, UnauthRej=
                                {v.unauthorized_rejection_rate ?? "—"}, Avg=
                                {v.mean_latency_ms}ms
                              </li>
                            ),
                          )}
                        </ul>
                      )}
                    </div>
                  )}
                </div>
              )}
            </Card>
          </>
        ) : (
          <EmptyState
            title="Analytics unavailable"
            description="Select an owner-authorized property to inspect executive metrics."
          />
        )}
      </div>
    </AuthenticatedShell>
  );
}
