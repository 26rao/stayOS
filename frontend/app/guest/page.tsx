"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useCallback, useEffect, useState } from "react";

import {
  IconBed,
  IconBookOpen,
  IconClipboardList,
  IconLogOut,
  IconSparkles,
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
import { ApiError, clearGuestToken, getGuestToken, guestFetch } from "@/lib/api";
import { useRealtimeSync } from "@/lib/useRealtimeSync";

interface GuestMe {
  stay_id: string;
  hotel_name: string;
  room_number: string;
  guest_name: string;
  arrival_date: string;
  departure_date: string;
  booking_reference: string;
  expires_at: string;
}

interface MenuItem {
  id: string;
  name: string;
  price_paise: number;
  available: boolean;
}

interface OrderItemOut {
  id: string;
  menu_item_name: string;
  quantity: number;
  unit_price_snapshot: number;
  line_total_paise: number;
}

interface OrderOut {
  id: string;
  status: string;
  total_paise: number;
  items: OrderItemOut[];
  created_at: string;
}

interface ServiceRequestOut {
  id: string;
  category: string;
  department: string;
  description: string;
  priority: string;
  status: string;
  created_at: string;
}

interface InvoiceLineOut {
  id: string;
  description: string;
  amount_paise: number;
}

interface InvoiceOut {
  id: string;
  status: string;
  total_paise: number;
  paid_paise: number;
  balance_due_paise: number;
  lines: InvoiceLineOut[];
}

interface KnowledgeCitation {
  chunk_id: string;
  title: string;
  version: number;
  page: number;
  snippet: string;
}

interface KnowledgeQueryOut {
  answer: string;
  abstained: boolean;
  citations: KnowledgeCitation[];
}

interface AssistantPendingAction {
  action_id: string;
  tool: string;
  summary: string;
  total_paise?: number | null;
  currency?: string;
}

interface AssistantToolResult {
  action_id: string;
  tool: string;
  status: string;
  summary: Record<string, unknown>;
}

interface AssistantResponse {
  run_id: string;
  conversation_id: string;
  status: string;
  reply: string;
  clarifying_questions: string[];
  pending_actions: AssistantPendingAction[];
  tool_results?: AssistantToolResult[];
  tool_calls_used: number;
}

interface ChatTurn {
  role: "user" | "assistant";
  text: string;
  status?: string;
  pendingActions?: AssistantPendingAction[];
  toolHighlights?: string[];
  citations?: Array<{ title: string; page?: number }>;
}

function friendlyAssistantStatus(status?: string): {
  label: string;
  variant: "success" | "gold" | "warning" | "danger" | "neutral";
} {
  switch (status) {
    case "completed":
      return { label: "Done", variant: "success" };
    case "awaiting_confirmation":
      return { label: "Needs confirmation", variant: "gold" };
    case "needs_clarification":
      return { label: "Quick question", variant: "warning" };
    case "partial_success":
      return { label: "Partially completed", variant: "warning" };
    case "rejected":
    case "failed":
      return { label: "Could not complete", variant: "danger" };
    default:
      return { label: "Updated", variant: "neutral" };
  }
}

function friendlyToolLabel(tool: string, status: string): string | null {
  if (status === "rejected" || status === "failed") {
    return "Request could not be completed";
  }
  switch (tool) {
    case "search_policy":
      return "Checked hotel guide";
    case "get_menu":
      return "Checked dining menu";
    case "get_order_status":
      return "Checked order status";
    case "create_service_request":
      return "Service request sent to team";
    case "prepare_food_order":
      return "Prepared room service order";
    case "confirm_food_order":
      return "Room service order confirmed";
    default:
      return null;
  }
}

function extractCitations(results?: AssistantToolResult[]): Array<{ title: string; page?: number }> {
  if (!Array.isArray(results)) return [];
  const out: Array<{ title: string; page?: number }> = [];
  for (const r of results) {
    const rawCits = r.summary?.citations;
    if (Array.isArray(rawCits)) {
      for (const c of rawCits) {
        if (c && typeof c === "object" && "title" in c) {
          out.push({
            title: String((c as { title: unknown }).title),
            page:
              typeof (c as { page?: unknown }).page === "number"
                ? (c as { page: number }).page
                : undefined,
          });
        }
      }
    }
  }
  return out;
}

const CONCIERGE_SUGGESTIONS = [
  "What time is breakfast?",
  "Request 2 extra bath towels",
  "What is on the room service menu?",
];

export default function GuestHomePage() {
  const router = useRouter();
  const [guest, setGuest] = useState<GuestMe | null>(null);
  const [menu, setMenu] = useState<MenuItem[]>([]);
  const [orders, setOrders] = useState<OrderOut[]>([]);
  const [requests, setRequests] = useState<ServiceRequestOut[]>([]);
  const [invoice, setInvoice] = useState<InvoiceOut | null>(null);
  const [cart, setCart] = useState<Record<string, number>>({});
  const [reqCategory, setReqCategory] = useState("towels");
  const [reqPriority, setReqPriority] = useState("normal");
  const [reqDesc, setReqDesc] = useState("");
  const [loading, setLoading] = useState(true);
  const [placing, setPlacing] = useState(false);
  const [requesting, setRequesting] = useState(false);
  const [policyQuestion, setPolicyQuestion] = useState("");
  const [askingPolicy, setAskingPolicy] = useState(false);
  const [policyAnswer, setPolicyAnswer] = useState<KnowledgeQueryOut | null>(
    null,
  );
  const [assistantInput, setAssistantInput] = useState("");
  const [assistantConvId, setAssistantConvId] = useState<string | null>(null);
  const [assistantTurns, setAssistantTurns] = useState<ChatTurn[]>([]);
  const [assistantBusy, setAssistantBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [serviceNotice, setServiceNotice] = useState<string | null>(null);

  const loadOrders = useCallback(async () => {
    const res = await guestFetch<{ items: OrderOut[] }>(
      "/api/v1/guest/orders?limit=50",
    );
    setOrders(res.items);
  }, []);

  const loadRequests = useCallback(async () => {
    const res = await guestFetch<{ items: ServiceRequestOut[] }>(
      "/api/v1/guest/requests?limit=50",
    );
    setRequests(res.items);
  }, []);

  const loadInvoice = useCallback(async () => {
    const res = await guestFetch<InvoiceOut>("/api/v1/guest/invoice");
    setInvoice(res);
  }, []);

  const syncGuestSnapshot = useCallback(async () => {
    await Promise.all([loadOrders(), loadRequests(), loadInvoice()]);
  }, [loadInvoice, loadOrders, loadRequests]);

  const realtimeStatus = useRealtimeSync({
    path: "/api/v1/ws/guest",
    token: getGuestToken(),
    enabled: Boolean(guest),
    onSync: syncGuestSnapshot,
  });

  const loadPortal = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [me, menuRes, ordersRes, reqRes, invRes] = await Promise.all([
        guestFetch<GuestMe>("/api/v1/guest/me"),
        guestFetch<{ items: MenuItem[] }>("/api/v1/guest/menu?limit=100"),
        guestFetch<{ items: OrderOut[] }>("/api/v1/guest/orders?limit=50"),
        guestFetch<{ items: ServiceRequestOut[] }>(
          "/api/v1/guest/requests?limit=50",
        ),
        guestFetch<InvoiceOut>("/api/v1/guest/invoice"),
      ]);
      setGuest(me);
      setMenu(menuRes.items);
      setOrders(ordersRes.items);
      setRequests(reqRes.items);
      setInvoice(invRes);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        clearGuestToken();
        router.replace("/guest/access");
        return;
      }
      setError(
        err instanceof Error ? err.message : "Could not load guest portal",
      );
    } finally {
      setLoading(false);
    }
  }, [router]);

  useEffect(() => {
    void loadPortal();
  }, [loadPortal]);

  function updateQty(menuItemId: string, delta: number) {
    setCart((prev) => {
      const next = (prev[menuItemId] ?? 0) + delta;
      if (next <= 0) {
        const copy = { ...prev };
        delete copy[menuItemId];
        return copy;
      }
      return { ...prev, [menuItemId]: next };
    });
  }

  const cartEntries = Object.entries(cart).filter(([, q]) => q > 0);
  const cartTotalPaise = cartEntries.reduce((acc, [id, qty]) => {
    const item = menu.find((m) => m.id === id);
    return acc + (item ? item.price_paise * qty : 0);
  }, 0);

  async function handlePlaceOrder() {
    if (cartEntries.length === 0) return;
    setPlacing(true);
    setError(null);
    setServiceNotice(null);
    try {
      const idemKey =
        typeof crypto !== "undefined" && "randomUUID" in crypto
          ? crypto.randomUUID()
          : `${Date.now()}-${Math.random()}`;
      await guestFetch<OrderOut>("/api/v1/guest/orders", {
        method: "POST",
        headers: { "Idempotency-Key": idemKey },
        body: JSON.stringify({
          items: cartEntries.map(([menu_item_id, quantity]) => ({
            menu_item_id,
            quantity,
          })),
        }),
      });
      setCart({});
      setServiceNotice("Your room service order has been sent to the kitchen.");
      await Promise.all([loadOrders(), loadInvoice()]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not place order");
    } finally {
      setPlacing(false);
    }
  }

  async function handleSubmitRequest(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!reqDesc.trim()) return;
    setRequesting(true);
    setError(null);
    setServiceNotice(null);
    try {
      await guestFetch<ServiceRequestOut>("/api/v1/guest/requests", {
        method: "POST",
        body: JSON.stringify({
          category: reqCategory,
          priority: reqPriority,
          description: reqDesc.trim(),
        }),
      });
      setReqDesc("");
      setServiceNotice("Your request has been assigned to our hotel team.");
      await loadRequests();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not submit request");
    } finally {
      setRequesting(false);
    }
  }

  async function sendConciergeMessage(text: string, confirmActionId?: string) {
    const msg = text.trim();
    if (!msg) return;
    setError(null);
    setAssistantBusy(true);
    if (!confirmActionId) {
      setAssistantTurns((prev) => [...prev, { role: "user", text: msg }]);
      setAssistantInput("");
    }
    try {
      const res = await guestFetch<AssistantResponse>(
        "/api/v1/guest/assistant/messages",
        {
          method: "POST",
          body: JSON.stringify({
            message: msg,
            conversation_id: assistantConvId,
            ...(confirmActionId ? { confirm_action_id: confirmActionId } : {}),
          }),
        },
      );
      setAssistantConvId(res.conversation_id);
      const highlights = (res.tool_results ?? [])
        .map((t) => friendlyToolLabel(t.tool, t.status))
        .filter((v): v is string => Boolean(v));
      const citations = extractCitations(res.tool_results);

      setAssistantTurns((prev) => [
        ...prev,
        {
          role: "assistant",
          text: res.reply,
          status: res.status,
          pendingActions: res.pending_actions,
          toolHighlights: Array.from(new Set(highlights)),
          citations,
        },
      ]);
      await syncGuestSnapshot();
    } catch (err) {
      const errMsg =
        err instanceof Error ? err.message : "Concierge request failed";
      setAssistantTurns((prev) => [
        ...prev,
        {
          role: "assistant",
          text: errMsg,
          status: "failed",
        },
      ]);
    } finally {
      setAssistantBusy(false);
    }
  }

  function handleSignOut() {
    clearGuestToken();
    router.push("/guest/access");
  }

  return (
    <div className="min-h-screen bg-ivory pb-24 text-ink md:pb-12">
      {/* Top Stay Bar */}
      <header className="sticky top-0 z-30 border-b border-border-warm bg-surface/95 backdrop-blur-xs">
        <div className="mx-auto flex max-w-4xl items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="min-w-0">
            <Link
              href="/"
              className="text-[11px] font-semibold uppercase tracking-wider text-gold"
            >
              StayOS Guest Portal
            </Link>
            <h1 className="truncate text-lg font-semibold tracking-tight text-ink sm:text-xl">
              {guest ? guest.hotel_name : "Your Stay"}
            </h1>
          </div>
          <div className="flex items-center gap-2">
            {realtimeStatus === "live" && (
              <Badge variant="success">Live updates</Badge>
            )}
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={handleSignOut}
            >
              <IconLogOut className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Lock session</span>
            </Button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-4xl space-y-6 px-4 py-6 sm:px-6">
        {error && <ErrorBanner message={error} onRetry={() => void loadPortal()} />}

        {serviceNotice && (
          <div
            role="status"
            className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm font-medium text-emerald-900"
          >
            {serviceNotice}
          </div>
        )}

        {loading ? (
          <div className="space-y-4">
            <Skeleton className="h-32 w-full" />
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              <Skeleton className="h-20 w-full" />
              <Skeleton className="h-20 w-full" />
              <Skeleton className="h-20 w-full" />
              <Skeleton className="h-20 w-full" />
            </div>
            <Skeleton className="h-64 w-full" />
          </div>
        ) : guest ? (
          <>
            {/* Welcome Card */}
            <section
              id="overview"
              className="rounded-2xl bg-forest p-6 text-white shadow-xs"
            >
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div>
                  <Badge variant="gold">Checked In</Badge>
                  <h2 className="mt-3 text-xl font-semibold sm:text-2xl">
                    Welcome, {guest.guest_name} · Room {guest.room_number}
                  </h2>
                  <p className="mt-1 text-sm text-white/80">
                    Booking Ref{" "}
                    <span className="font-mono text-white">
                      {guest.booking_reference}
                    </span>{" "}
                    · {guest.arrival_date} → {guest.departure_date}
                  </p>
                </div>
                {invoice && (
                  <a
                    href="#invoice"
                    className="rounded-xl border border-white/15 bg-white/10 px-4 py-2.5 text-right text-xs hover:bg-white/15"
                  >
                    <span className="block text-white/75">Current Balance</span>
                    <span className="mt-0.5 block text-base font-semibold text-gold">
                      ₹{(invoice.balance_due_paise / 100).toFixed(0)}
                    </span>
                  </a>
                )}
              </div>

              {/* Quick Service Cards */}
              <div className="mt-5 grid grid-cols-2 gap-2.5 sm:grid-cols-4">
                <a
                  href="#concierge"
                  className="rounded-xl bg-white/10 p-3 text-xs font-medium text-white hover:bg-white/15"
                >
                  <IconSparkles className="mb-1.5 h-4 w-4 text-gold" />
                  AI Concierge
                </a>
                <a
                  href="#dining"
                  className="rounded-xl bg-white/10 p-3 text-xs font-medium text-white hover:bg-white/15"
                >
                  <IconUtensils className="mb-1.5 h-4 w-4 text-gold" />
                  In-Room Dining
                </a>
                <a
                  href="#requests"
                  onClick={() => setReqCategory("towels")}
                  className="rounded-xl bg-white/10 p-3 text-xs font-medium text-white hover:bg-white/15"
                >
                  <IconBed className="mb-1.5 h-4 w-4 text-gold" />
                  Housekeeping
                </a>
                <a
                  href="#requests"
                  onClick={() => setReqCategory("hvac")}
                  className="rounded-xl bg-white/10 p-3 text-xs font-medium text-white hover:bg-white/15"
                >
                  <IconClipboardList className="mb-1.5 h-4 w-4 text-gold" />
                  Maintenance
                </a>
              </div>
            </section>

            {/* AI Stay Concierge */}
            <Card id="concierge" className="p-5 sm:p-6">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-forest text-gold">
                      <IconSparkles className="h-4 w-4" />
                    </span>
                    <div>
                      <h2 className="text-base font-semibold text-ink">
                        AI Stay Concierge
                      </h2>
                      <p className="text-xs text-ink-muted">
                        Ask hotel questions, request towels or repairs, check
                        orders, or prepare dining orders.
                      </p>
                    </div>
                  </div>
                </div>
              </div>

              {/* Suggested Quick Requests */}
              <div className="mt-4 flex flex-wrap gap-2">
                {CONCIERGE_SUGGESTIONS.map((suggestion) => (
                  <button
                    key={suggestion}
                    type="button"
                    disabled={assistantBusy}
                    onClick={() => void sendConciergeMessage(suggestion)}
                    className="rounded-full border border-border-warm bg-ivory px-3 py-1.5 text-xs font-medium text-ink-muted transition-colors hover:border-forest/40 hover:text-ink cursor-pointer"
                  >
                    {suggestion}
                  </button>
                ))}
              </div>

              {/* Conversation Thread */}
              {assistantTurns.length > 0 && (
                <div className="mt-4 space-y-3 rounded-xl border border-border-warm bg-ivory/60 p-4">
                  {assistantTurns.map((turn, idx) => {
                    const badgeMeta = friendlyAssistantStatus(turn.status);
                    return (
                      <div
                        key={idx}
                        className={`flex flex-col ${
                          turn.role === "user" ? "items-end" : "items-start"
                        }`}
                      >
                        <div
                          className={`max-w-[90%] rounded-2xl px-4 py-3 text-sm sm:max-w-[82%] ${
                            turn.role === "user"
                              ? "bg-forest text-white"
                              : "border border-border-warm bg-surface text-ink shadow-2xs"
                          }`}
                        >
                          {turn.role === "assistant" && turn.status && (
                            <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
                              <Badge variant={badgeMeta.variant}>
                                {badgeMeta.label}
                              </Badge>
                              {turn.toolHighlights?.map((h) => (
                                <Badge key={h} variant="neutral">
                                  {h}
                                </Badge>
                              ))}
                            </div>
                          )}

                          <p className="whitespace-pre-line leading-relaxed">
                            {turn.text}
                          </p>

                          {turn.citations && turn.citations.length > 0 && (
                            <div className="mt-2 flex flex-wrap gap-1.5 border-t border-border-warm pt-2 text-[11px] text-ink-muted">
                              {turn.citations.map((c, cIdx) => (
                                <span
                                  key={`${c.title}-${cIdx}`}
                                  className="rounded bg-ivory px-2 py-0.5"
                                >
                                  Source: {c.title}
                                  {c.page ? ` (p.${c.page})` : ""}
                                </span>
                              ))}
                            </div>
                          )}

                          {turn.pendingActions &&
                            turn.pendingActions.length > 0 && (
                              <div className="mt-3 space-y-2 border-t border-border-warm pt-3">
                                {turn.pendingActions.map((act) => (
                                  <div
                                    key={act.action_id}
                                    className="rounded-xl border border-gold/40 bg-gold-soft/50 p-3"
                                  >
                                    <p className="text-xs font-semibold text-ink">
                                      Confirm your request
                                    </p>
                                    <p className="mt-0.5 text-xs text-ink-muted">
                                      {act.summary}
                                      {typeof act.total_paise === "number"
                                        ? ` · Total ₹${(act.total_paise / 100).toFixed(0)}`
                                        : ""}
                                    </p>
                                    <Button
                                      type="button"
                                      size="sm"
                                      variant="primary"
                                      disabled={assistantBusy}
                                      className="mt-2"
                                      onClick={() =>
                                        void sendConciergeMessage(
                                          `Confirm ${act.action_id}`,
                                          act.action_id,
                                        )
                                      }
                                    >
                                      Confirm: {act.summary}
                                    </Button>
                                  </div>
                                ))}
                              </div>
                            )}
                        </div>
                      </div>
                    );
                  })}
                  {assistantBusy && (
                    <p className="text-xs text-ink-muted">
                      Concierge is checking your stay details...
                    </p>
                  )}
                </div>
              )}

              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void sendConciergeMessage(assistantInput);
                }}
                className="mt-4 flex flex-col gap-2 sm:flex-row"
              >
                <input
                  type="text"
                  placeholder="e.g. What time is breakfast and please send extra towels"
                  value={assistantInput}
                  onChange={(e) => setAssistantInput(e.target.value)}
                  className="h-11 flex-1 rounded-lg border border-border-warm bg-surface px-3.5 text-sm"
                />
                <Button type="submit" disabled={assistantBusy} className="h-11">
                  {assistantBusy ? "Sending..." : "Send"}
                </Button>
              </form>
            </Card>

            {/* Dining & Room Service */}
            <Card id="dining" className="p-5 sm:p-6">
              <div className="flex items-center justify-between">
                <div>
                  <h2 className="text-base font-semibold text-ink">
                    Room Service Menu
                  </h2>
                  <p className="text-xs text-ink-muted">
                    Orders go directly to our kitchen and appear on your stay
                    folio.
                  </p>
                </div>
                <IconUtensils className="h-5 w-5 text-forest" />
              </div>

              {menu.length === 0 ? (
                <div className="mt-4">
                  <EmptyState
                    title="Menu temporarily unavailable"
                    description="Room service items will appear here once active."
                  />
                </div>
              ) : (
                <ul className="mt-4 divide-y divide-border-warm">
                  {menu.map((item) => {
                    const qty = cart[item.id] ?? 0;
                    return (
                      <li
                        key={item.id}
                        className="flex items-center justify-between gap-4 py-3 text-sm"
                      >
                        <div>
                          <p className="font-medium text-ink">
                            {item.name}{" "}
                            {!item.available && (
                              <Badge variant="neutral" className="ml-1">
                                Unavailable
                              </Badge>
                            )}
                          </p>
                          <p className="text-xs text-ink-muted">
                            ₹{(item.price_paise / 100).toFixed(0)}
                          </p>
                        </div>
                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            aria-label={`Remove ${item.name}`}
                            onClick={() => updateQty(item.id, -1)}
                            disabled={qty === 0}
                            className="h-8 w-8 rounded-lg border border-border-warm bg-surface text-sm font-medium disabled:opacity-40 cursor-pointer"
                          >
                            -
                          </button>
                          <span className="w-5 text-center text-sm font-semibold">
                            {qty}
                          </span>
                          <button
                            type="button"
                            aria-label={`Add ${item.name}`}
                            onClick={() => updateQty(item.id, 1)}
                            disabled={!item.available}
                            className="h-8 w-8 rounded-lg border border-border-warm bg-surface text-sm font-medium disabled:opacity-40 cursor-pointer"
                          >
                            +
                          </button>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              )}

              {cartEntries.length > 0 && (
                <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-forest/20 bg-forest-soft/60 p-4">
                  <p className="text-sm font-semibold text-ink">
                    Order total: ₹{(cartTotalPaise / 100).toFixed(0)}
                  </p>
                  <Button
                    type="button"
                    onClick={handlePlaceOrder}
                    disabled={placing}
                  >
                    {placing ? "Placing order..." : "Place order"}
                  </Button>
                </div>
              )}
            </Card>

            {/* Housekeeping & Maintenance */}
            <Card id="requests" className="p-5 sm:p-6">
              <h2 className="text-base font-semibold text-ink">
                Housekeeping &amp; Maintenance
              </h2>
              <p className="mt-0.5 text-xs text-ink-muted">
                Send a direct request to housekeeping or engineering.
              </p>
              <form onSubmit={handleSubmitRequest} className="mt-4 space-y-3">
                <div className="grid gap-3 sm:grid-cols-2">
                  <div>
                    <label
                      htmlFor="req-category"
                      className="block text-xs font-medium text-ink"
                    >
                      Category
                    </label>
                    <select
                      id="req-category"
                      value={reqCategory}
                      onChange={(e) => setReqCategory(e.target.value)}
                      className="mt-1 h-10 w-full rounded-lg border border-border-warm bg-surface px-3 text-sm"
                    >
                      <option value="towels">Towels (Housekeeping)</option>
                      <option value="cleaning">Room cleaning (Housekeeping)</option>
                      <option value="amenities">Amenities (Housekeeping)</option>
                      <option value="housekeeping">Other housekeeping</option>
                      <option value="plumbing">Plumbing (Maintenance)</option>
                      <option value="electrical">Electrical (Maintenance)</option>
                      <option value="hvac">AC / HVAC (Maintenance)</option>
                      <option value="maintenance">Other maintenance</option>
                    </select>
                  </div>
                  <div>
                    <label
                      htmlFor="req-priority"
                      className="block text-xs font-medium text-ink"
                    >
                      Priority
                    </label>
                    <select
                      id="req-priority"
                      value={reqPriority}
                      onChange={(e) => setReqPriority(e.target.value)}
                      className="mt-1 h-10 w-full rounded-lg border border-border-warm bg-surface px-3 text-sm"
                    >
                      <option value="low">Low</option>
                      <option value="normal">Normal</option>
                      <option value="high">High</option>
                      <option value="urgent">Urgent</option>
                    </select>
                  </div>
                </div>
                <div>
                  <label
                    htmlFor="req-desc"
                    className="block text-xs font-medium text-ink"
                  >
                    Details
                  </label>
                  <input
                    id="req-desc"
                    type="text"
                    required
                    placeholder="e.g. Two extra bath towels please"
                    value={reqDesc}
                    onChange={(e) => setReqDesc(e.target.value)}
                    className="mt-1 h-10 w-full rounded-lg border border-border-warm bg-surface px-3 text-sm"
                  />
                </div>
                <Button type="submit" disabled={requesting}>
                  {requesting ? "Submitting..." : "Submit request"}
                </Button>
              </form>
            </Card>

            {/* Request & Order Status */}
            <div id="status" className="grid gap-6 md:grid-cols-2">
              <Card className="p-5 sm:p-6">
                <h2 className="text-base font-semibold text-ink">
                  Request Status
                </h2>
                {requests.length === 0 ? (
                  <p className="mt-3 text-sm text-ink-muted">
                    No active service requests yet.
                  </p>
                ) : (
                  <ul className="mt-3 space-y-2.5">
                    {requests.map((r) => (
                      <li
                        key={r.id}
                        className="flex items-start justify-between gap-2 rounded-xl border border-border-warm bg-ivory/60 p-3 text-sm"
                      >
                        <div>
                          <p className="font-medium capitalize text-ink">
                            {r.category}
                          </p>
                          <p className="text-xs text-ink-muted">
                            {r.description}
                          </p>
                        </div>
                        <Badge variant="forest">{r.status}</Badge>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>

              <Card className="p-5 sm:p-6">
                <h2 className="text-base font-semibold text-ink">Your Orders</h2>
                {orders.length === 0 ? (
                  <p className="mt-3 text-sm text-ink-muted">
                    No room service orders placed yet.
                  </p>
                ) : (
                  <ul className="mt-3 space-y-2.5">
                    {orders.map((order) => (
                      <li
                        key={order.id}
                        className="rounded-xl border border-border-warm bg-ivory/60 p-3 text-sm"
                      >
                        <div className="flex items-center justify-between font-medium">
                          <Badge variant="gold">{order.status}</Badge>
                          <span className="font-semibold text-ink">
                            ₹{(order.total_paise / 100).toFixed(0)}
                          </span>
                        </div>
                        <p className="mt-1.5 text-xs text-ink-muted">
                          {order.items
                            .map((i) => `${i.quantity}× ${i.menu_item_name}`)
                            .join(", ")}
                        </p>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
            </div>

            {/* Stay Invoice & Hotel Guide */}
            <div className="grid gap-6 md:grid-cols-2">
              {invoice && (
                <Card id="invoice" className="p-5 sm:p-6">
                  <div className="flex items-center justify-between">
                    <h2 className="text-base font-semibold text-ink">
                      Stay Invoice
                    </h2>
                    <Badge variant="neutral">{invoice.status}</Badge>
                  </div>
                  <ul className="mt-3 divide-y divide-border-warm text-sm">
                    {invoice.lines.map((line) => (
                      <li key={line.id} className="flex justify-between py-2">
                        <span className="text-ink-muted">{line.description}</span>
                        <span className="font-medium text-ink">
                          ₹{(line.amount_paise / 100).toFixed(0)}
                        </span>
                      </li>
                    ))}
                  </ul>
                  <div className="mt-3 flex justify-between border-t border-border-warm pt-3 text-sm font-semibold text-ink">
                    <span>
                      Paid ₹{(invoice.paid_paise / 100).toFixed(0)}
                    </span>
                    <span>
                      Balance ₹{(invoice.balance_due_paise / 100).toFixed(0)}
                    </span>
                  </div>
                </Card>
              )}

              <Card className="p-5 sm:p-6">
                <div className="flex items-center gap-2">
                  <IconBookOpen className="h-4 w-4 text-forest" />
                  <h2 className="text-base font-semibold text-ink">
                    Hotel Guide &amp; Policies
                  </h2>
                </div>
                <form
                  onSubmit={async (e) => {
                    e.preventDefault();
                    if (!policyQuestion.trim()) return;
                    setError(null);
                    setAskingPolicy(true);
                    try {
                      const res = await guestFetch<KnowledgeQueryOut>(
                        "/api/v1/guest/knowledge/query",
                        {
                          method: "POST",
                          body: JSON.stringify({
                            query: policyQuestion.trim(),
                            top_k: 5,
                          }),
                        },
                      );
                      setPolicyAnswer(res);
                    } catch (err) {
                      setError(
                        err instanceof Error
                          ? err.message
                          : "Could not query hotel documents",
                      );
                    } finally {
                      setAskingPolicy(false);
                    }
                  }}
                  className="mt-3 flex gap-2"
                >
                  <input
                    type="text"
                    placeholder="Ask about Wi-Fi, breakfast, checkout..."
                    value={policyQuestion}
                    onChange={(e) => setPolicyQuestion(e.target.value)}
                    className="h-10 flex-1 rounded-lg border border-border-warm bg-surface px-3 text-sm"
                  />
                  <Button type="submit" disabled={askingPolicy}>
                    {askingPolicy ? "..." : "Ask"}
                  </Button>
                </form>
                {policyAnswer && (
                  <div className="mt-3 space-y-2 rounded-xl border border-border-warm bg-ivory/70 p-3 text-sm">
                    <p className="text-ink">{policyAnswer.answer}</p>
                    {policyAnswer.citations.length > 0 && (
                      <ul className="space-y-1 border-t border-border-warm pt-2 text-xs text-ink-muted">
                        {policyAnswer.citations.map((c) => (
                          <li key={c.chunk_id}>
                            Source: {c.title} (p.{c.page})
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                )}
              </Card>
            </div>
          </>
        ) : null}
      </main>

      {/* Mobile Bottom Navigation */}
      {guest && (
        <nav
          aria-label="Guest mobile navigation"
          className="fixed inset-x-0 bottom-0 z-40 border-t border-border-warm bg-surface/95 px-2 py-2 backdrop-blur-xs md:hidden"
        >
          <div className="grid grid-cols-5 gap-1 text-center text-[11px] font-medium text-ink-muted">
            <a href="#overview" className="rounded-lg py-1.5 hover:bg-ivory hover:text-forest">
              Stay
            </a>
            <a href="#concierge" className="rounded-lg py-1.5 hover:bg-ivory hover:text-forest">
              Concierge
            </a>
            <a href="#dining" className="rounded-lg py-1.5 hover:bg-ivory hover:text-forest">
              Dining
            </a>
            <a href="#requests" className="rounded-lg py-1.5 hover:bg-ivory hover:text-forest">
              Requests
            </a>
            <a href="#invoice" className="rounded-lg py-1.5 hover:bg-ivory hover:text-forest">
              Invoice
            </a>
          </div>
        </nav>
      )}
    </div>
  );
}
