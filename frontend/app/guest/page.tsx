"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useCallback, useEffect, useState } from "react";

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
}

interface AssistantResponse {
  run_id: string;
  conversation_id: string;
  status: string;
  reply: string;
  clarifying_questions: string[];
  pending_actions: AssistantPendingAction[];
  tool_calls_used: number;
}

interface ChatTurn {
  role: "user" | "assistant";
  text: string;
  status?: string;
  pendingActions?: AssistantPendingAction[];
}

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

  useEffect(() => {
    let cancelled = false;
    Promise.all([
      guestFetch<GuestMe>("/api/v1/guest/me"),
      guestFetch<{ items: MenuItem[] }>("/api/v1/guest/menu?limit=100"),
      guestFetch<{ items: OrderOut[] }>("/api/v1/guest/orders?limit=50"),
      guestFetch<{ items: ServiceRequestOut[] }>(
        "/api/v1/guest/requests?limit=50",
      ),
      guestFetch<InvoiceOut>("/api/v1/guest/invoice"),
    ])
      .then(([me, menuRes, ordersRes, reqRes, invRes]) => {
        if (cancelled) return;
        setGuest(me);
        setMenu(menuRes.items);
        setOrders(ordersRes.items);
        setRequests(reqRes.items);
        setInvoice(invRes);
      })
      .catch((err) => {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 401) {
          clearGuestToken();
          router.replace("/guest/access");
          return;
        }
        setError(
          err instanceof Error ? err.message : "Could not load guest portal",
        );
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [router]);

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
      await loadOrders();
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
      await loadRequests();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not submit request");
    } finally {
      setRequesting(false);
    }
  }

  function handleSignOut() {
    clearGuestToken();
    router.push("/guest/access");
  }

  return (
    <main className="mx-auto max-w-2xl space-y-6 px-6 py-10">
      <header className="flex items-center justify-between border-b border-slate-200 pb-4">
        <div>
          <Link
            href="/"
            className="text-xs font-medium uppercase tracking-wider text-slate-500"
          >
            StayOS Guest
          </Link>
          <h1 className="text-2xl font-semibold tracking-tight">
            {guest ? guest.hotel_name : "Your Stay"}
          </h1>
          {realtimeStatus !== "idle" && (
            <p className="text-xs text-slate-500">Sync: {realtimeStatus}</p>
          )}
        </div>
        <button
          type="button"
          onClick={handleSignOut}
          className="rounded-md border border-slate-300 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-100"
        >
          Lock session
        </button>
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
        <p className="text-sm text-slate-500">Loading your stay...</p>
      ) : guest ? (
        <>
          <section className="rounded-lg border border-slate-200 bg-white p-5">
            <h2 className="text-lg font-semibold">
              Welcome, {guest.guest_name} · Room {guest.room_number}
            </h2>
            <p className="mt-1 text-sm text-slate-600">
              Ref <span className="font-mono">{guest.booking_reference}</span> ·{" "}
              {guest.arrival_date} → {guest.departure_date}
            </p>
          </section>

          <section className="rounded-lg border border-slate-200 bg-white p-5">
            <h2 className="text-base font-semibold">Room Service Menu</h2>
            {menu.length === 0 ? (
              <p className="mt-2 text-sm text-slate-500">
                No menu items available right now.
              </p>
            ) : (
              <ul className="mt-3 divide-y divide-slate-200">
                {menu.map((item) => {
                  const qty = cart[item.id] ?? 0;
                  return (
                    <li
                      key={item.id}
                      className="flex items-center justify-between gap-4 py-3 text-sm"
                    >
                      <div>
                        <p className="font-medium">
                          {item.name}{" "}
                          {!item.available && (
                            <span className="ml-1 rounded bg-slate-100 px-1.5 py-0.5 text-xs text-slate-500">
                              Unavailable
                            </span>
                          )}
                        </p>
                        <p className="text-slate-600">
                          ₹{(item.price_paise / 100).toFixed(0)}
                        </p>
                      </div>
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => updateQty(item.id, -1)}
                          disabled={qty === 0}
                          className="h-7 w-7 rounded border border-slate-300 text-xs disabled:opacity-40"
                        >
                          -
                        </button>
                        <span className="w-5 text-center">{qty}</span>
                        <button
                          type="button"
                          onClick={() => updateQty(item.id, 1)}
                          disabled={!item.available}
                          className="h-7 w-7 rounded border border-slate-300 text-xs disabled:opacity-40"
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
              <div className="mt-4 flex items-center justify-between border-t border-slate-200 pt-4">
                <p className="text-sm font-semibold">
                  Cart total: ₹{(cartTotalPaise / 100).toFixed(0)}
                </p>
                <button
                  type="button"
                  onClick={handlePlaceOrder}
                  disabled={placing}
                  className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
                >
                  {placing ? "Placing..." : "Place order"}
                </button>
              </div>
            )}
          </section>

          <section className="rounded-lg border border-slate-200 bg-white p-5">
            <h2 className="text-base font-semibold">
              Housekeeping &amp; Maintenance Request
            </h2>
            <form onSubmit={handleSubmitRequest} className="mt-3 space-y-3">
              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label
                    htmlFor="req-category"
                    className="block text-xs font-medium text-slate-700"
                  >
                    Category
                  </label>
                  <select
                    id="req-category"
                    value={reqCategory}
                    onChange={(e) => setReqCategory(e.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
                  >
                    <option value="towels">Towels</option>
                    <option value="cleaning">Room cleaning</option>
                    <option value="amenities">Amenities</option>
                    <option value="housekeeping">Other housekeeping</option>
                    <option value="plumbing">Plumbing</option>
                    <option value="electrical">Electrical</option>
                    <option value="hvac">AC / HVAC</option>
                    <option value="maintenance">Other maintenance</option>
                  </select>
                </div>
                <div>
                  <label
                    htmlFor="req-priority"
                    className="block text-xs font-medium text-slate-700"
                  >
                    Priority
                  </label>
                  <select
                    id="req-priority"
                    value={reqPriority}
                    onChange={(e) => setReqPriority(e.target.value)}
                    className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm"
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
                  className="block text-xs font-medium text-slate-700"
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
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
                />
              </div>
              <button
                type="submit"
                disabled={requesting}
                className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
              >
                {requesting ? "Submitting..." : "Submit request"}
              </button>
            </form>

            {requests.length > 0 && (
              <ul className="mt-4 space-y-2 border-t border-slate-200 pt-4">
                {requests.map((r) => (
                  <li
                    key={r.id}
                    className="flex items-center justify-between rounded border border-slate-200 p-2.5 text-sm"
                  >
                    <div>
                      <span className="font-medium capitalize">
                        {r.category}
                      </span>{" "}
                      · <span className="text-slate-600">{r.description}</span>
                    </div>
                    <span className="text-xs font-medium uppercase">
                      {r.status}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="rounded-lg border border-slate-200 bg-white p-5">
            <h2 className="text-base font-semibold">Your Orders</h2>
            {orders.length === 0 ? (
              <p className="mt-2 text-sm text-slate-500">
                You have not placed any room-service orders yet.
              </p>
            ) : (
              <ul className="mt-3 space-y-3">
                {orders.map((order) => (
                  <li
                    key={order.id}
                    className="rounded border border-slate-200 p-3 text-sm"
                  >
                    <div className="flex items-center justify-between font-medium">
                      <span className="uppercase">{order.status}</span>
                      <span>₹{(order.total_paise / 100).toFixed(0)}</span>
                    </div>
                    <p className="mt-1 text-xs text-slate-600">
                      {order.items
                        .map((i) => `${i.quantity}× ${i.menu_item_name}`)
                        .join(", ")}
                    </p>
                  </li>
                ))}
              </ul>
            )}
          </section>

          {invoice && (
            <section className="rounded-lg border border-slate-200 bg-white p-5">
              <div className="flex items-center justify-between">
                <h2 className="text-base font-semibold">Stay Invoice</h2>
                <span className="text-xs font-medium uppercase">
                  {invoice.status}
                </span>
              </div>
              <ul className="mt-3 divide-y divide-slate-200 text-sm">
                {invoice.lines.map((line) => (
                  <li key={line.id} className="flex justify-between py-2">
                    <span>{line.description}</span>
                    <span>₹{(line.amount_paise / 100).toFixed(0)}</span>
                  </li>
                ))}
              </ul>
              <div className="mt-3 flex justify-between border-t border-slate-200 pt-3 text-sm font-semibold">
                <span>Total (Paid ₹{(invoice.paid_paise / 100).toFixed(0)})</span>
                <span>Balance ₹{(invoice.balance_due_paise / 100).toFixed(0)}</span>
              </div>
            </section>
          )}

          <section className="space-y-3 rounded-lg border border-slate-200 bg-white p-5">
            <h2 className="text-base font-semibold">Hotel Guide &amp; Policies</h2>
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
              className="flex gap-2"
            >
              <input
                type="text"
                placeholder="Ask about Wi-Fi, breakfast, checkout..."
                value={policyQuestion}
                onChange={(e) => setPolicyQuestion(e.target.value)}
                className="flex-1 rounded-md border border-slate-300 px-3 py-1.5 text-sm"
              />
              <button
                type="submit"
                disabled={askingPolicy}
                className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
              >
                {askingPolicy ? "Asking..." : "Ask"}
              </button>
            </form>
            {policyAnswer && (
              <div className="space-y-2 rounded border border-slate-200 bg-slate-50 p-3 text-sm">
                <p>{policyAnswer.answer}</p>
                {policyAnswer.citations.length > 0 && (
                  <ul className="space-y-1 border-t border-slate-200 pt-2 text-xs text-slate-600">
                    {policyAnswer.citations.map((c) => (
                      <li key={c.chunk_id}>
                        Source: {c.title} (v{c.version}, p.{c.page})
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </section>

          <section className="space-y-3 rounded-lg border border-slate-200 bg-white p-5">
            <h2 className="text-base font-semibold">AI Stay Concierge</h2>
            <p className="text-xs text-slate-500">
              Ask policies, request towels/maintenance, check order status, or
              prepare a room-service order (paid orders require your confirmation).
            </p>
            {assistantTurns.length > 0 && (
              <div className="space-y-2 rounded border border-slate-200 bg-slate-50 p-3 text-sm">
                {assistantTurns.map((turn, idx) => (
                  <div key={idx} className="space-y-1">
                    <p
                      className={
                        turn.role === "user"
                          ? "font-medium text-slate-900"
                          : "whitespace-pre-line text-slate-700"
                      }
                    >
                      <span className="mr-1.5 text-xs uppercase text-slate-400">
                        {turn.role === "user" ? "You:" : `Concierge (${turn.status ?? "ok"}):`}
                      </span>
                      {turn.text}
                    </p>
                    {turn.pendingActions && turn.pendingActions.length > 0 && (
                      <div className="flex flex-wrap gap-2 pt-1">
                        {turn.pendingActions.map((act) => (
                          <button
                            key={act.action_id}
                            type="button"
                            disabled={assistantBusy}
                            onClick={async () => {
                              setAssistantBusy(true);
                              setError(null);
                              try {
                                const res = await guestFetch<AssistantResponse>(
                                  "/api/v1/guest/assistant/messages",
                                  {
                                    method: "POST",
                                    body: JSON.stringify({
                                      message: `Confirm ${act.action_id}`,
                                      conversation_id: assistantConvId,
                                      confirm_action_id: act.action_id,
                                    }),
                                  },
                                );
                                setAssistantConvId(res.conversation_id);
                                setAssistantTurns((prev) => [
                                  ...prev,
                                  {
                                    role: "assistant",
                                    text: res.reply,
                                    status: res.status,
                                    pendingActions: res.pending_actions,
                                  },
                                ]);
                                await syncGuestSnapshot();
                              } catch (err) {
                                setError(
                                  err instanceof Error
                                    ? err.message
                                    : "Confirmation failed",
                                );
                              } finally {
                                setAssistantBusy(false);
                              }
                            }}
                            className="rounded bg-emerald-700 px-3 py-1 text-xs font-medium text-white hover:bg-emerald-800 disabled:opacity-50"
                          >
                            Confirm: {act.summary}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                const msg = assistantInput.trim();
                if (!msg) return;
                setError(null);
                setAssistantBusy(true);
                setAssistantTurns((prev) => [...prev, { role: "user", text: msg }]);
                setAssistantInput("");
                try {
                  const res = await guestFetch<AssistantResponse>(
                    "/api/v1/guest/assistant/messages",
                    {
                      method: "POST",
                      body: JSON.stringify({
                        message: msg,
                        conversation_id: assistantConvId,
                      }),
                    },
                  );
                  setAssistantConvId(res.conversation_id);
                  setAssistantTurns((prev) => [
                    ...prev,
                    {
                      role: "assistant",
                      text: res.reply,
                      status: res.status,
                      pendingActions: res.pending_actions,
                    },
                  ]);
                  await syncGuestSnapshot();
                } catch (err) {
                  setError(
                    err instanceof Error
                      ? err.message
                      : "Concierge request failed",
                  );
                } finally {
                  setAssistantBusy(false);
                }
              }}
              className="flex gap-2"
            >
              <input
                type="text"
                placeholder="e.g. What time is breakfast and please send extra towels"
                value={assistantInput}
                onChange={(e) => setAssistantInput(e.target.value)}
                className="flex-1 rounded-md border border-slate-300 px-3 py-1.5 text-sm"
              />
              <button
                type="submit"
                disabled={assistantBusy}
                className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
              >
                {assistantBusy ? "Sending..." : "Send"}
              </button>
            </form>
          </section>
        </>
      ) : null}
    </main>
  );
}
