"use client";

import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { FormEvent, Suspense, useCallback, useEffect, useState } from "react";

import {
  ApiError,
  apiFetch,
  clearStoredToken,
  getStoredToken,
} from "@/lib/api";

interface InvoiceLine {
  id: string;
  source_type: string;
  description: string;
  amount_paise: number;
}

interface Payment {
  id: string;
  provider: string;
  provider_reference: string;
  amount_paise: number;
  status: string;
}

interface Invoice {
  id: string;
  hotel_id: string;
  stay_id: string;
  guest_name: string;
  room_number: string;
  booking_reference: string;
  status: "draft" | "finalized" | "paid";
  total_paise: number;
  paid_paise: number;
  balance_due_paise: number;
  lines: InvoiceLine[];
  payments: Payment[];
}

function BillingCheckoutView() {
  const params = useParams<{ stayId: string }>();
  const searchParams = useSearchParams();
  const router = useRouter();

  const stayId = params?.stayId ?? "";
  const hotelId = searchParams.get("hotel") ?? "";

  const [invoice, setInvoice] = useState<Invoice | null>(null);
  const [payAmountRupees, setPayAmountRupees] = useState("");
  const [payRef, setPayRef] = useState("");
  const [overrideReason, setOverrideReason] = useState("");
  const [checkedOutMsg, setCheckedOutMsg] = useState<string | null>(null);
  const [feedbackToken, setFeedbackToken] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadInvoice = useCallback(async () => {
    if (!hotelId || !stayId) return;
    const inv = await apiFetch<Invoice>(
      `/api/v1/hotels/${hotelId}/stays/${stayId}/invoice`,
    );
    setInvoice(inv);
    setPayAmountRupees((inv.balance_due_paise / 100).toFixed(0));
  }, [hotelId, stayId]);

  useEffect(() => {
    if (!getStoredToken()) {
      router.replace("/login");
      return;
    }
    if (!hotelId || !stayId) {
      setLoading(false);
      setError("Missing hotel or stay identifier.");
      return;
    }

    let cancelled = false;
    setLoading(true);
    loadInvoice()
      .catch((err) => {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 401) {
          clearStoredToken();
          router.replace("/login");
          return;
        }
        setError(err instanceof Error ? err.message : "Failed to load invoice");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [hotelId, loadInvoice, router, stayId]);

  async function handleFinalize() {
    if (!hotelId || !stayId) return;
    setError(null);
    try {
      const updated = await apiFetch<Invoice>(
        `/api/v1/hotels/${hotelId}/stays/${stayId}/finalize-invoice`,
        { method: "POST" },
      );
      setInvoice(updated);
      setPayAmountRupees((updated.balance_due_paise / 100).toFixed(0));
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not finalize invoice",
      );
    }
  }

  async function handleRecordPayment(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!hotelId || !invoice) return;
    setError(null);
    try {
      const paise = Math.round(Number(payAmountRupees) * 100);
      const updated = await apiFetch<Invoice>(
        `/api/v1/hotels/${hotelId}/invoices/${invoice.id}/record-payment`,
        {
          method: "POST",
          body: JSON.stringify({
            amount_paise: paise,
            provider: "manual_demo",
            provider_reference: payRef.trim() || `DEMO-${Date.now()}`,
          }),
        },
      );
      setInvoice(updated);
      setPayRef("");
      setPayAmountRupees((updated.balance_due_paise / 100).toFixed(0));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not record payment");
    }
  }

  async function handleCheckOut(withOverride = false) {
    if (!hotelId || !stayId) return;
    setError(null);
    try {
      const res = await apiFetch<{
        room_number: string;
        sessions_revoked: number;
        feedback_token?: string | null;
      }>(`/api/v1/hotels/${hotelId}/stays/${stayId}/check-out`, {
        method: "POST",
        body: JSON.stringify({
          settlement_override: withOverride,
          override_reason: withOverride ? overrideReason.trim() : null,
        }),
      });
      setCheckedOutMsg(
        `Checked out Room ${res.room_number}. Revoked ${res.sessions_revoked} guest session(s) and created cleaning task.`,
      );
      setFeedbackToken(res.feedback_token ?? null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Check-out failed");
    }
  }

  return (
    <main className="mx-auto max-w-3xl space-y-6 px-6 py-10">
      <header className="flex items-center justify-between border-b border-slate-200 pb-4">
        <div>
          <Link
            href="/staff/reservations"
            className="text-xs font-medium text-slate-600 hover:text-slate-900"
          >
            ← Reservations &amp; Check-In
          </Link>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight">
            Billing &amp; Check-Out
          </h1>
        </div>
      </header>

      {error && (
        <p
          role="alert"
          className="rounded-md bg-red-50 px-4 py-2.5 text-sm text-red-700"
        >
          {error}
        </p>
      )}

      {checkedOutMsg && (
        <div className="space-y-1 rounded-md bg-emerald-50 px-4 py-3 text-sm font-medium text-emerald-900">
          <p>{checkedOutMsg}</p>
          {feedbackToken && (
            <p className="text-xs">
              Post-checkout feedback link:{" "}
              <Link
                href={`/feedback?token=${encodeURIComponent(feedbackToken)}`}
                className="underline"
              >
                Open feedback form
              </Link>
            </p>
          )}
        </div>
      )}

      {loading ? (
        <p className="text-sm text-slate-500">Loading invoice...</p>
      ) : invoice ? (
        <>
          <section className="rounded-lg border border-slate-200 bg-white p-5 text-sm">
            <div className="flex flex-wrap justify-between gap-2">
              <div>
                <h2 className="text-base font-semibold">
                  {invoice.guest_name} · Room {invoice.room_number}
                </h2>
                <p className="text-xs text-slate-500">
                  Ref {invoice.booking_reference}
                </p>
              </div>
              <span className="rounded bg-slate-100 px-2.5 py-1 text-xs font-semibold uppercase">
                {invoice.status}
              </span>
            </div>

            <ul className="mt-4 divide-y divide-slate-200">
              {invoice.lines.map((line) => (
                <li key={line.id} className="flex justify-between py-2">
                  <span>{line.description}</span>
                  <span>₹{(line.amount_paise / 100).toFixed(0)}</span>
                </li>
              ))}
            </ul>

            <div className="mt-3 flex justify-between border-t border-slate-200 pt-3 font-semibold">
              <span>Total: ₹{(invoice.total_paise / 100).toFixed(0)}</span>
              <span>Paid: ₹{(invoice.paid_paise / 100).toFixed(0)}</span>
              <span>
                Balance: ₹{(invoice.balance_due_paise / 100).toFixed(0)}
              </span>
            </div>

            {invoice.status === "draft" && (
              <button
                type="button"
                onClick={handleFinalize}
                className="mt-4 rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
              >
                Finalize invoice
              </button>
            )}
          </section>

          {invoice.status === "finalized" && invoice.balance_due_paise > 0 && (
            <form
              onSubmit={handleRecordPayment}
              className="grid gap-3 rounded-lg border border-slate-200 bg-white p-5 sm:grid-cols-3 sm:items-end"
            >
              <div>
                <label
                  htmlFor="pay-amount"
                  className="block text-xs font-medium text-slate-700"
                >
                  Amount (INR)
                </label>
                <input
                  id="pay-amount"
                  type="number"
                  min="1"
                  required
                  value={payAmountRupees}
                  onChange={(e) => setPayAmountRupees(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
                />
              </div>
              <div>
                <label
                  htmlFor="pay-ref"
                  className="block text-xs font-medium text-slate-700"
                >
                  Demo receipt reference
                </label>
                <input
                  id="pay-ref"
                  type="text"
                  placeholder="e.g. CASH-001"
                  value={payRef}
                  onChange={(e) => setPayRef(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
                />
              </div>
              <button
                type="submit"
                className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
              >
                Record demo payment
              </button>
            </form>
          )}

          {invoice.payments.length > 0 && (
            <section className="rounded-lg border border-slate-200 bg-white p-5 text-sm">
              <h2 className="font-semibold">Recorded Payments</h2>
              <ul className="mt-2 divide-y divide-slate-200">
                {invoice.payments.map((p) => (
                  <li key={p.id} className="flex justify-between py-2">
                    <span>
                      {p.provider} ({p.provider_reference})
                    </span>
                    <span>
                      ₹{(p.amount_paise / 100).toFixed(0)} · {p.status}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {!checkedOutMsg && invoice.status !== "draft" && (
            <section className="space-y-3 rounded-lg border border-slate-200 bg-white p-5 text-sm">
              <button
                type="button"
                onClick={() => handleCheckOut(false)}
                className="rounded-md bg-emerald-700 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-600"
              >
                Complete check-out
              </button>
              {invoice.balance_due_paise > 0 && (
                <div className="flex flex-wrap items-center gap-2 border-t border-slate-200 pt-3">
                  <input
                    type="text"
                    placeholder="Owner override reason (if unpaid)"
                    value={overrideReason}
                    onChange={(e) => setOverrideReason(e.target.value)}
                    className="flex-1 rounded-md border border-slate-300 px-3 py-1.5 text-sm"
                  />
                  <button
                    type="button"
                    onClick={() => handleCheckOut(true)}
                    className="rounded-md border border-amber-500 px-3 py-1.5 text-xs font-medium text-amber-800 hover:bg-amber-50"
                  >
                    Owner override check-out
                  </button>
                </div>
              )}
            </section>
          )}
        </>
      ) : null}
    </main>
  );
}

export default function StaffBillingPage() {
  return (
    <Suspense
      fallback={
        <main className="mx-auto max-w-3xl px-6 py-10 text-sm text-slate-500">
          Loading billing...
        </main>
      }
    >
      <BillingCheckoutView />
    </Suspense>
  );
}
