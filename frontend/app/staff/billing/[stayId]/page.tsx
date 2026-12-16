"use client";

import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { FormEvent, Suspense, useCallback, useEffect, useState } from "react";

import { AuthenticatedShell } from "@/components/shell/AuthenticatedShell";
import {
  Badge,
  Button,
  Card,
  ErrorBanner,
  Skeleton,
} from "@/components/ui/primitives";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/lib/auth";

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
  stay_id: string;
  hotel_id: string;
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
  const { activeMembership, activeRole } = useAuth();
  const stayId = params?.stayId ?? "";
  const hotelId =
    searchParams.get("hotel") || activeMembership?.hotel_id || "";

  const [invoice, setInvoice] = useState<Invoice | null>(null);
  const [payAmountRupees, setPayAmountRupees] = useState("");
  const [payRef, setPayRef] = useState("");
  const [overrideReason, setOverrideReason] = useState("");
  const [loading, setLoading] = useState(true);
  const [checkedOutMsg, setCheckedOutMsg] = useState<string | null>(null);
  const [feedbackToken, setFeedbackToken] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadInvoice = useCallback(async () => {
    if (!hotelId || !stayId) return;
    setLoading(true);
    setError(null);
    try {
      const inv = await apiFetch<Invoice>(
        `/api/v1/hotels/${hotelId}/stays/${stayId}/invoice`,
      );
      setInvoice(inv);
      setPayAmountRupees((inv.balance_due_paise / 100).toFixed(0));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load invoice");
    } finally {
      setLoading(false);
    }
  }, [hotelId, stayId]);

  useEffect(() => {
    if (!hotelId || !stayId) {
      setLoading(false);
      return;
    }
    void loadInvoice();
  }, [hotelId, loadInvoice, stayId]);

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
    <AuthenticatedShell
      title="Guest Folio & Check-Out"
      subtitle="Finalize charges, record payments, complete check-out, and generate post-stay feedback."
      allowedRoles={["owner", "manager", "reception"]}
      actions={
        <Link
          href="/staff/reservations"
          className="inline-flex h-8 items-center rounded-lg border border-border-warm bg-surface px-3 text-xs font-medium text-ink hover:bg-ivory"
        >
          ← Reservations
        </Link>
      }
    >
      <div className="mx-auto max-w-3xl space-y-6">
        {error && <ErrorBanner message={error} onRetry={() => void loadInvoice()} />}

        {checkedOutMsg && (
          <Card className="border-emerald-200 bg-emerald-50 p-5 text-sm text-emerald-950">
            <Badge variant="success">Checked Out</Badge>
            <p className="mt-2 font-medium">{checkedOutMsg}</p>
            {feedbackToken && (
              <p className="mt-2 text-xs">
                Post-checkout feedback link:{" "}
                <Link
                  href={`/feedback?token=${encodeURIComponent(feedbackToken)}`}
                  className="font-semibold text-forest underline"
                >
                  Open feedback link
                </Link>
              </p>
            )}
          </Card>
        )}

        {loading ? (
          <Skeleton className="h-64 w-full" />
        ) : invoice ? (
          <>
            <Card className="p-6 text-sm">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h2 className="text-lg font-semibold text-ink">
                    {invoice.guest_name} · Room {invoice.room_number}
                  </h2>
                  <p className="mt-0.5 text-xs text-ink-muted">
                    Booking Ref{" "}
                    <span className="font-mono text-ink">
                      {invoice.booking_reference}
                    </span>
                  </p>
                </div>
                <Badge
                  variant={
                    invoice.status === "paid"
                      ? "success"
                      : invoice.status === "finalized"
                        ? "gold"
                        : "neutral"
                  }
                >
                  {invoice.status}
                </Badge>
              </div>

              <ul className="mt-5 divide-y divide-border-warm">
                {invoice.lines.map((line) => (
                  <li key={line.id} className="flex justify-between py-2.5">
                    <span className="text-ink-muted">{line.description}</span>
                    <span className="font-medium text-ink">
                      ₹{(line.amount_paise / 100).toFixed(0)}
                    </span>
                  </li>
                ))}
              </ul>

              <div className="mt-4 grid grid-cols-3 gap-3 border-t border-border-warm pt-4 text-xs sm:text-sm">
                <div>
                  <span className="block text-ink-muted">Total</span>
                  <span className="font-semibold text-ink">
                    ₹{(invoice.total_paise / 100).toFixed(0)}
                  </span>
                </div>
                <div>
                  <span className="block text-ink-muted">Paid</span>
                  <span className="font-semibold text-emerald-800">
                    ₹{(invoice.paid_paise / 100).toFixed(0)}
                  </span>
                </div>
                <div>
                  <span className="block text-ink-muted">Balance Due</span>
                  <span className="font-semibold text-ink">
                    ₹{(invoice.balance_due_paise / 100).toFixed(0)}
                  </span>
                </div>
              </div>

              {invoice.status === "draft" && (
                <Button type="button" onClick={handleFinalize} className="mt-5">
                  Finalize invoice
                </Button>
              )}
            </Card>

            {invoice.status === "finalized" && invoice.balance_due_paise > 0 && (
              <Card className="p-5">
                <h3 className="text-sm font-semibold text-ink">
                  Record Payment
                </h3>
                <form
                  onSubmit={handleRecordPayment}
                  className="mt-3 grid gap-3 sm:grid-cols-3 sm:items-end"
                >
                  <div>
                    <label
                      htmlFor="pay-amount"
                      className="block text-xs font-medium text-ink-muted"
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
                      className="mt-1 h-10 w-full rounded-lg border border-border-warm bg-surface px-3 text-sm"
                    />
                  </div>
                  <div>
                    <label
                      htmlFor="pay-ref"
                      className="block text-xs font-medium text-ink-muted"
                    >
                      Receipt reference
                    </label>
                    <input
                      id="pay-ref"
                      type="text"
                      placeholder="e.g. CASH-001"
                      value={payRef}
                      onChange={(e) => setPayRef(e.target.value)}
                      className="mt-1 h-10 w-full rounded-lg border border-border-warm bg-surface px-3 text-sm"
                    />
                  </div>
                  <Button type="submit">Record demo payment</Button>
                </form>
              </Card>
            )}

            {invoice.payments.length > 0 && (
              <Card className="p-5 text-sm">
                <h3 className="font-semibold text-ink">Recorded Payments</h3>
                <ul className="mt-3 divide-y divide-border-warm">
                  {invoice.payments.map((p) => (
                    <li key={p.id} className="flex justify-between py-2">
                      <span className="text-ink-muted">
                        {p.provider} ({p.provider_reference})
                      </span>
                      <span className="font-medium text-ink">
                        ₹{(p.amount_paise / 100).toFixed(0)} · {p.status}
                      </span>
                    </li>
                  ))}
                </ul>
              </Card>
            )}

            {!checkedOutMsg && invoice.status !== "draft" && (
              <Card className="space-y-4 p-5 text-sm">
                <Button
                  type="button"
                  onClick={() => handleCheckOut(false)}
                >
                  Complete check-out
                </Button>
                {invoice.balance_due_paise > 0 && activeRole === "owner" && (
                  <div className="flex flex-wrap items-center gap-2 border-t border-border-warm pt-4">
                    <input
                      type="text"
                      placeholder="Owner override reason (required for unpaid check-out)"
                      value={overrideReason}
                      onChange={(e) => setOverrideReason(e.target.value)}
                      className="h-9 flex-1 rounded-lg border border-border-warm bg-surface px-3 text-sm"
                    />
                    <Button
                      type="button"
                      size="sm"
                      variant="secondary"
                      onClick={() => handleCheckOut(true)}
                      className="border-amber-400 text-amber-900 hover:bg-amber-50"
                    >
                      Owner override check-out
                    </Button>
                  </div>
                )}
              </Card>
            )}
          </>
        ) : null}
      </div>
    </AuthenticatedShell>
  );
}

export default function StaffBillingPage() {
  return (
    <Suspense
      fallback={
        <main className="mx-auto max-w-3xl px-6 py-10 text-sm text-ink-muted">
          Loading billing...
        </main>
      }
    >
      <BillingCheckoutView />
    </Suspense>
  );
}
