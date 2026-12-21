"use client";

import Image from "next/image";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useCallback, useEffect, useRef, useState } from "react";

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
import { ApiError, guestFetch } from "@/lib/api";
import { hotelDisplayName } from "@/lib/hotelDisplayName";
import { useRealtimeSync } from "@/lib/useRealtimeSync";

interface GuestMe {
  stay_id: string;
  hotel_name: string;
  hotel_slug?: string;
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

const DEMO_MENU_GROUPS = {
  "Breakfast": ["Seasonal Fruit Bowl", "Banana Bread", "Eggs on Sourdough", "Coconut Granola", "Masala Dosa", "Steamed Idli", "Courtyard Poha", "Banyan Breakfast Thali"],
  "Small plates & mains": ["Club Sandwich", "Vegetable Biryani", "Tomato Basil Soup", "Paneer Tikka", "Lemon Rice", "Dal Tadka", "Garden Salad", "Roasted Vegetable Toast"],
  "Desserts": ["Coconut Rice Pudding", "Chocolate Pot"],
  "Drinks": ["Masala Chai & Filter Coffee Combo", "Cardamom Chai", "Banyan Cold Brew", "Fresh Lime Soda", "Mango Lassi", "Ginger Cooler"],
};

function menuCategory(name: string, demo: boolean) {
  if (!demo) return "Room service";
  return Object.entries(DEMO_MENU_GROUPS).find(([, names]) => names.includes(name))?.[0] ?? "Room service";
}

const ORDER_STAGES = [
  { label: "Received", statuses: ["placed", "accepted"] },
  { label: "Preparing", statuses: ["preparing"] },
  { label: "Ready", statuses: ["ready"] },
  { label: "Delivered", statuses: ["delivered"] },
];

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
  if (status === "pending_confirmation" && tool === "prepare_food_order") {
    return "Prepared room service order";
  }
  if (status !== "executed" && status !== "replayed") {
    return ["rejected", "failed", "unauthorized", "invalid_argument"].includes(status)
      ? "Request could not be completed"
      : null;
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

const GUEST_NAV = [
  { href: "#overview", label: "Stay", icon: IconBed },
  { href: "#dining", label: "Dining", icon: IconUtensils },
  { href: "#status", label: "Activity", icon: IconClipboardList },
  { href: "#guide", label: "Guide", icon: IconBookOpen },
  { href: "#concierge", label: "Concierge", icon: IconSparkles },
];

const GUIDE_QUESTIONS = ["When is breakfast?", "How do I connect to Wi-Fi?", "When is checkout?"];
const STAY_DATE = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
const GUEST_AMOUNT = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", minimumFractionDigits: 0 });

function serviceStatus(status: string) {
  return status.replaceAll("_", " ");
}

export default function GuestHomePage() {
  const router = useRouter();
  const [guest, setGuest] = useState<GuestMe | null>(null);
  const [menu, setMenu] = useState<MenuItem[]>([]);
  const [orders, setOrders] = useState<OrderOut[]>([]);
  const [requests, setRequests] = useState<ServiceRequestOut[]>([]);
  const [invoice, setInvoice] = useState<InvoiceOut | null>(null);
  const [cart, setCart] = useState<Record<string, number>>({});
  const [menuFilter, setMenuFilter] = useState("");
  const [reviewOrder, setReviewOrder] = useState(false);
  const [orderError, setOrderError] = useState<string | null>(null);
  const orderKeys = useRef(new Map<string, string>());
  const orderInFlight = useRef(false);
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
  const [activeSection, setActiveSection] = useState("#overview");
  const [policyError, setPolicyError] = useState<string | null>(null);

  useEffect(() => {
    const syncSection = () => setActiveSection(window.location.hash || "#overview");
    syncSection();
    window.addEventListener("hashchange", syncSection);
    return () => window.removeEventListener("hashchange", syncSection);
  }, []);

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

  const loadMenu = useCallback(async () => {
    const result = await guestFetch<{ items: MenuItem[] }>("/api/v1/guest/menu?limit=100");
    setMenu(result.items);
  }, []);

  const syncGuestSnapshot = useCallback(async () => {
    await Promise.all([loadOrders(), loadRequests(), loadInvoice(), loadMenu()]);
  }, [loadInvoice, loadMenu, loadOrders, loadRequests]);

  const getRealtimeProtocols = useCallback(async () => {
    const { ticket } = await guestFetch<{ ticket: string }>("/api/v1/guest/realtime-ticket", { method: "POST" });
    return ["stayos-guest-v1", ticket];
  }, []);

  const realtimeStatus = useRealtimeSync({
    path: "/api/v1/ws/guest",
    getProtocols: getRealtimeProtocols,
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
        setGuest(null);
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
    setReviewOrder(false);
    setOrderError(null);
    setCart((prev) => {
      const next = Math.min(50, (prev[menuItemId] ?? 0) + delta);
      if (next <= 0) {
        const copy = { ...prev };
        delete copy[menuItemId];
        return copy;
      }
      return { ...prev, [menuItemId]: next };
    });
  }

  const cartEntries = Object.entries(cart).sort(([a], [b]) => a.localeCompare(b));
  const cartLines = cartEntries.map(([id, quantity]) => ({ id, quantity, item: menu.find((entry) => entry.id === id) }));
  const cartTotalPaise = cartLines.reduce((total, line) => total + (line.item?.price_paise ?? 0) * line.quantity, 0);
  const unavailableCart = cartLines.some((line) => !line.item?.available);
  const isDemoDining = guest?.hotel_slug === "banyan-courtyard-demo";
  const categories = Array.from(new Set(menu.map((item) => menuCategory(item.name, isDemoDining))));
  const visibleMenu = menu.filter((item) => !menuFilter || menuCategory(item.name, isDemoDining) === menuFilter);

  async function handlePlaceOrder() {
    if (!reviewOrder || unavailableCart || !cartEntries.length || orderInFlight.current) return;
    setPlacing(true);
    setOrderError(null);
    setServiceNotice(null);
    orderInFlight.current = true;
    const body = JSON.stringify({
      items: cartEntries.map(([menu_item_id, quantity]) => ({ menu_item_id, quantity })),
    });
    const key = orderKeys.current.get(body) ?? (crypto.randomUUID?.() ?? String(Date.now()) + Math.random());
    orderKeys.current.set(body, key);
    try {
      const placed = await guestFetch<OrderOut>("/api/v1/guest/orders", {
        method: "POST",
        headers: { "Idempotency-Key": key },
        body,
      });
      orderKeys.current.delete(body);
      setOrders((items) => [placed, ...items.filter((item) => item.id !== placed.id)]);
      setCart({});
      setReviewOrder(false);
      setServiceNotice("Your room service order has been sent to the kitchen.");
      void Promise.allSettled([loadOrders(), loadMenu(), loadInvoice()]);
    } catch (err) {
      setOrderError(err instanceof ApiError && (err.status === 0 || err.status >= 500)
        ? "We couldn't confirm your order. Retry with the same cart to check the original request."
        : err instanceof Error ? err.message : "Could not place order");
      if (err instanceof ApiError && err.status === 409) void loadMenu().catch(() => undefined);
    } finally {
      orderInFlight.current = false;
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
      void syncGuestSnapshot().catch(() => setError("Your activity couldn't refresh. Retry to see the latest orders and requests."));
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

  async function askGuide(question: string) {
    const query = question.trim();
    if (!query || askingPolicy) return;
    setPolicyQuestion(query);
    setPolicyError(null);
    setAskingPolicy(true);
    setPolicyAnswer(null);
    try {
      const answer = await guestFetch<KnowledgeQueryOut>("/api/v1/guest/knowledge/query", {
        method: "POST",
        body: JSON.stringify({ query, top_k: 5 }),
      });
      setPolicyAnswer(answer);
    } catch (err) {
      setPolicyError(err instanceof Error ? err.message : "Could not search the hotel guide");
    } finally {
      setAskingPolicy(false);
    }
  }

  async function handleSignOut() {
    try {
      await guestFetch<void>("/api/v1/guest/session", { method: "DELETE" });
    } catch (err) {
      if (!(err instanceof ApiError && err.status === 401)) {
        setError("Your session couldn't be locked. Try again before handing over this device.");
        return;
      }
    }
    setGuest(null);
    router.replace("/guest/access");
  }

  return (
    <div className="min-h-screen bg-ivory pb-[calc(5.5rem+env(safe-area-inset-bottom))] text-ink md:pb-12">
      {/* Top Stay Bar */}
      <header className="sticky top-0 z-30 border-b border-border-warm bg-surface">
        <div className="mx-auto flex max-w-4xl items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="min-w-0">
            <Link
              href="/"
              className="text-[11px] font-semibold uppercase tracking-wider text-gold-ink"
            >
              StayOS · Guest access
            </Link>
            <h1 className="truncate text-lg font-semibold tracking-tight text-ink sm:text-xl">
              {guest ? hotelDisplayName(guest.hotel_name) : "Your Stay"}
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
              aria-label="Lock session"
              className="min-h-11 min-w-11"
              onClick={() => void handleSignOut()}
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
              className="scroll-mt-24 rounded-panel bg-forest p-5 text-white sm:p-8"
            >
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div>
                  <p className="text-xs font-semibold uppercase tracking-[0.16em] text-gold">Your stay</p>
                  <h2 className="mt-3 text-balance font-editorial text-3xl tracking-tight sm:text-4xl">
                    Welcome, {guest.guest_name} · Room {guest.room_number}
                  </h2>
                  <dl className="mt-4 flex flex-wrap gap-x-6 gap-y-3 text-sm">
                    <div>
                      <dt className="text-xs text-white/70">Check-in</dt>
                      <dd className="mt-1">{STAY_DATE.format(new Date(guest.arrival_date))}</dd>
                    </div>
                    <div>
                      <dt className="text-xs text-white/70">Checkout</dt>
                      <dd className="mt-1">{STAY_DATE.format(new Date(guest.departure_date))}</dd>
                    </div>
                    <div>
                      <dt className="text-xs text-white/70">Booking reference</dt>
                      <dd className="mt-1 font-mono">{guest.booking_reference}</dd>
                    </div>
                  </dl>
                </div>
                {invoice && (
                  <a
                    href="#invoice"
                    className="rounded-xl border border-white/15 bg-white/10 px-4 py-2.5 text-right text-xs hover:bg-white/15"
                  >
                    <span className="block text-white/75">Current Balance</span>
                    <span className="mt-0.5 block text-base font-semibold text-gold">
                      {GUEST_AMOUNT.format(invoice.balance_due_paise / 100)}
                    </span>
                  </a>
                )}
              </div>

            </section>

            <nav aria-label="Stay shortcuts" className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
              <a
                href="#concierge"
                className="rounded-panel border border-border-warm bg-white p-4 text-sm font-medium text-ink hover:border-forest/45"
              >
                <IconSparkles className="mb-2 size-5 text-forest" />
                AI Concierge
              </a>
              <a
                href="#dining"
                className="rounded-panel border border-border-warm bg-white p-4 text-sm font-medium text-ink hover:border-forest/45"
              >
                <IconUtensils className="mb-2 size-5 text-forest" />
                In-Room Dining
              </a>
              <a
                href="#requests"
                onClick={() => setReqCategory("towels")}
                className="rounded-panel border border-border-warm bg-white p-4 text-sm font-medium text-ink hover:border-forest/45"
              >
                <IconBed className="mb-2 size-5 text-forest" />
                Housekeeping
              </a>
              <a
                href="#requests"
                onClick={() => setReqCategory("hvac")}
                className="rounded-panel border border-border-warm bg-white p-4 text-sm font-medium text-ink hover:border-forest/45"
              >
                <IconClipboardList className="mb-2 size-5 text-forest" />
                Maintenance
              </a>
            </nav>

            {/* AI Stay Concierge */}
            <Card id="concierge" className="scroll-mt-24 p-5 sm:p-6">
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
                    className="min-h-10 cursor-pointer rounded-full border border-border-warm bg-ivory px-3 py-2 text-xs font-medium text-ink-muted hover:border-forest/40 hover:text-ink"
                  >
                    {suggestion}
                  </button>
                ))}
              </div>

              {/* Conversation Thread */}
              {assistantTurns.length > 0 && (
                <div role="log" aria-label="Concierge conversation" className="mt-4 space-y-3 rounded-panel border border-border-warm bg-ivory/60 p-3 sm:p-4">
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

                          <p className="whitespace-pre-line break-words leading-relaxed">
                            <span className="sr-only">{turn.role === "user" ? "You: " : "Concierge: "}</span>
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
                                        ? ` · Total ${GUEST_AMOUNT.format(act.total_paise / 100)}`
                                        : ""}
                                    </p>
                                    <Button
                                      type="button"
                                      size="sm"
                                      variant="primary"
                                      disabled={assistantBusy}
                                      className="mt-2 min-h-11 whitespace-normal text-left"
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
                  aria-label="Message the AI concierge"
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
            <Card id="dining" className="scroll-mt-24 p-5 sm:p-6">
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

              {isDemoDining && (
                <figure className="mt-4 overflow-hidden rounded-panel border border-border-warm">
                  <div className="relative aspect-[2.55/1]">
                    <Image src="/demo/banyan-dining.webp" alt="Dosa, fruit and chai on a courtyard table" fill sizes="(min-width: 1024px) 720px, 90vw" className="object-cover" />
                  </div>
                  <figcaption className="bg-ivory px-3 py-1.5 text-xs text-ink-muted">Illustrative demo dining image</figcaption>
                </figure>
              )}
              <p className="mt-3 text-xs text-ink-muted">Ask reception about dietary requirements or allergens before placing an order.</p>
              {categories.length > 1 && (
                <div className="mt-3 flex flex-wrap gap-2" role="group" aria-label="Menu categories">
                  {["", ...categories].map((group) => (
                    <Button key={group} type="button" size="sm" variant={menuFilter === group ? "primary" : "secondary"} aria-pressed={menuFilter === group}
                      onClick={() => setMenuFilter(group)}>{group || "All"}</Button>
                  ))}
                </div>
              )}
              {menu.length === 0 ? (
                <div className="mt-4">
                  <EmptyState title="Menu temporarily unavailable" description="Room service items will appear here once active." />
                </div>
              ) : (
                <ul className="mt-3 divide-y divide-border-warm">
                  {visibleMenu.map((item) => {
                    const qty = cart[item.id] ?? 0;
                    return (
                      <li key={item.id} className="flex items-center justify-between gap-4 py-3 text-sm">
                        <div>
                          <p className="font-medium text-ink">{item.name} {!item.available && <Badge variant="neutral">Unavailable</Badge>}</p>
                          <p className="mt-0.5 text-xs text-ink-muted">{GUEST_AMOUNT.format(item.price_paise / 100)}</p>
                        </div>
                        <div className="flex shrink-0 items-center gap-2">
                          <Button type="button" size="sm" variant="secondary" aria-label={"Remove " + item.name} onClick={() => updateQty(item.id, -1)} disabled={qty === 0 || placing}>−</Button>
                          <span className="w-5 text-center font-semibold">{qty}</span>
                          <Button type="button" size="sm" variant="secondary" aria-label={"Add " + item.name} onClick={() => updateQty(item.id, 1)} disabled={!item.available || qty >= 50 || placing}>+</Button>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              )}
              {cartEntries.length > 0 && (
                <section aria-label="Room service cart" className="mt-4 space-y-3 rounded-panel border border-forest/20 bg-forest-soft p-4">
                  <h3 className="font-semibold text-forest">{reviewOrder ? "Confirm your room service order" : "Your cart"}</h3>
                  <ul className="space-y-1 text-sm">
                    {cartLines.map(({ id, item, quantity }) => (
                      <li key={id} className="flex justify-between gap-2">
                        <span>{quantity}× {item?.name ?? "Unavailable item"}</span>
                        {item && <span>{GUEST_AMOUNT.format(item.price_paise * quantity / 100)}</span>}
                      </li>
                    ))}
                  </ul>
                  {reviewOrder && <p className="text-sm text-ink-muted">Confirmed orders are charged to your room folio.</p>}
                  {unavailableCart && <p role="status" className="text-sm text-[#773631]">Remove unavailable items before ordering.</p>}
                  {orderError && <ErrorBanner message={orderError} />}
                  <div className="flex flex-wrap items-center justify-between gap-2 border-t border-forest/15 pt-3">
                    <strong>{GUEST_AMOUNT.format(cartTotalPaise / 100)}</strong>
                    {reviewOrder ? <div className="flex gap-2">
                      <Button type="button" variant="secondary" disabled={placing} onClick={() => setReviewOrder(false)}>Edit order</Button>
                      <Button type="button" onClick={() => void handlePlaceOrder()} disabled={placing || unavailableCart}>{placing ? "Confirming…" : "Confirm order"}</Button>
                    </div> : <Button type="button" disabled={unavailableCart} onClick={() => setReviewOrder(true)}>Review order</Button>}
                  </div>
                </section>
              )}
            </Card>

            {/* Housekeeping & Maintenance */}
            <Card id="requests" className="scroll-mt-24 p-5 sm:p-6">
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
            <div id="status" className="grid scroll-mt-24 gap-6 md:grid-cols-2">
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
                            {serviceStatus(r.category)}
                          </p>
                          <p className="text-xs text-ink-muted">
                            {r.description}
                          </p>
                          <time dateTime={r.created_at} className="mt-1 block text-xs text-ink-muted">
                            {STAY_DATE.format(new Date(r.created_at))}
                          </time>
                        </div>
                        <Badge variant="forest" className="shrink-0 capitalize">{serviceStatus(r.status)}</Badge>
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
                    {orders.map((order) => {
                      const stage = ORDER_STAGES.findIndex((step) => step.statuses.includes(order.status));
                      return <li
                        key={order.id}
                        className="rounded-xl border border-border-warm bg-ivory/60 p-3 text-sm"
                      >
                        <div className="flex items-center justify-between font-medium">
                          <Badge variant="gold" className="capitalize">{serviceStatus(order.status)}</Badge>
                          <span className="font-semibold text-ink">
                            {GUEST_AMOUNT.format(order.total_paise / 100)}
                          </span>
                        </div>
                        <p className="mt-1.5 text-xs text-ink-muted">
                          {order.items
                            .map((i) => `${i.quantity}× ${i.menu_item_name}`)
                            .join(", ")}
                        </p>
                        {stage >= 0 && (
                          <ol className="mt-3 grid grid-cols-2 gap-1 text-xs sm:grid-cols-4" aria-label="Order progress">
                            {ORDER_STAGES.map((step, index) => <li key={step.label} aria-current={index === stage ? "step" : undefined}
                              className={"rounded-control border px-2 py-1 " + (index <= stage ? "border-forest/15 bg-forest-soft text-forest" : "border-border-warm text-ink-muted")}>{step.label}</li>)}
                          </ol>
                        )}
                      </li>;
                    })}
                  </ul>
                )}
              </Card>
            </div>

            {/* Stay Invoice & Hotel Guide */}
            <div className="grid gap-6 md:grid-cols-2">
              {invoice && (
                <Card id="invoice" className="print-document scroll-mt-24 p-5 sm:p-6">
                  <div className="flex items-center justify-between">
                    <h2 className="text-base font-semibold text-ink">
                      Stay Invoice
                    </h2>
                    <Badge variant="neutral">{invoice.status}</Badge>
                  </div>
                  <p className="mt-1 text-sm text-ink-muted">{hotelDisplayName(guest.hotel_name)} · Room {guest.room_number} · {guest.booking_reference}</p>
                  <Button type="button" className="print:hidden mt-2" size="sm" variant="secondary" onClick={() => window.print()}>Print itemized invoice</Button>
                  <ul className="mt-3 divide-y divide-border-warm text-sm">
                    {invoice.lines.map((line) => (
                      <li key={line.id} className="flex justify-between py-2">
                        <span className="text-ink-muted">{line.description}</span>
                        <span className="font-medium text-ink">
                          {GUEST_AMOUNT.format(line.amount_paise / 100)}
                        </span>
                      </li>
                    ))}
                  </ul>
                  <div className="mt-3 flex justify-between border-t border-border-warm pt-3 text-sm font-semibold text-ink">
                    <span>Total {GUEST_AMOUNT.format(invoice.total_paise / 100)}</span>
                    <span>
                      Paid {GUEST_AMOUNT.format(invoice.paid_paise / 100)}
                    </span>
                    <span>
                      Balance {GUEST_AMOUNT.format(invoice.balance_due_paise / 100)}
                    </span>
                  </div>
                </Card>
              )}

              <Card id="guide" className="scroll-mt-24 p-5 sm:p-6">
                <div className="flex items-center gap-2">
                  <IconBookOpen className="h-4 w-4 text-forest" />
                  <h2 className="text-base font-semibold text-ink">
                    Hotel Guide &amp; Policies
                  </h2>
                </div>
                <div className="mt-3 flex flex-wrap gap-2">
                  {GUIDE_QUESTIONS.map((question) => (
                    <button key={question} type="button" disabled={askingPolicy}
                      className="min-h-10 rounded-full border border-border-warm bg-ivory px-3 py-2 text-xs font-medium hover:border-forest/40"
                      onClick={() => void askGuide(question)}
                    >
                      {question}
                    </button>
                  ))}
                </div>
                {policyError && <ErrorBanner message={policyError} className="mt-3" />}
                <form
                  onSubmit={(event) => {
                    event.preventDefault();
                    void askGuide(policyQuestion);
                  }}
                  className="mt-3 flex gap-2"
                >
                  <input
                    type="text"
                    aria-label="Search the hotel guide"
                    placeholder="Ask about hotel policies"
                    value={policyQuestion}
                    onChange={(e) => setPolicyQuestion(e.target.value)}
                    className="h-10 min-w-0 flex-1 rounded-control border border-border-warm bg-surface px-3 text-sm"
                  />
                  <Button type="submit" disabled={askingPolicy}>
                    {askingPolicy ? "Searching…" : "Ask"}
                  </Button>
                </form>
                {policyAnswer && (
                  <div role="status" className="mt-3 space-y-2 rounded-panel border border-border-warm bg-ivory/70 p-3 text-sm">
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

      {guest && (
        <nav aria-label="Guest mobile navigation" className="fixed inset-x-0 bottom-0 z-40 border-t border-border-warm bg-surface px-2 pb-[env(safe-area-inset-bottom)] md:hidden">
          <div className="grid grid-cols-5 gap-1 text-center">
            {GUEST_NAV.map(({ href, label, icon: Icon }) => (
              <a key={href} href={href} aria-current={activeSection === href ? "location" : undefined}
                className="my-1 flex min-h-12 flex-col items-center justify-center gap-0.5 rounded-control px-0.5 text-[11px] font-medium text-ink-muted hover:bg-ivory aria-[current=location]:bg-forest-soft aria-[current=location]:text-forest"
              >
                <Icon className="size-5" />
                {label}
              </a>
            ))}
          </div>
        </nav>
      )}
    </div>
  );
}
