"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { FormEvent, Suspense, useEffect, useState } from "react";

import { apiFetch } from "@/lib/api";
import { hotelDisplayName } from "@/lib/hotelDisplayName";

interface FeedbackContext {
  hotel_name: string;
  room_number: string;
  arrival_date: string;
  departure_date: string;
  expires_at: string;
}

function PublicFeedbackForm() {
  const searchParams = useSearchParams();
  const token = searchParams.get("token") ?? "";

  const [ctx, setCtx] = useState<FeedbackContext | null>(null);
  const [rating, setRating] = useState(5);
  const [comment, setComment] = useState("");
  const [loading, setLoading] = useState(true);
  const [submitted, setSubmitted] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!token) {
      setLoading(false);
      setError("Feedback token is missing from link.");
      return;
    }

    let cancelled = false;
    apiFetch<FeedbackContext>(
      `/api/v1/public/feedback?token=${encodeURIComponent(token)}`,
    )
      .then((res) => {
        if (!cancelled) setCtx(res);
      })
      .catch((err) => {
        if (!cancelled) {
          setError(
            err instanceof Error ? err.message : "Invalid or expired link.",
          );
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await apiFetch("/api/v1/public/feedback", {
        method: "POST",
        body: JSON.stringify({
          token,
          rating,
          comment: comment.trim() || null,
        }),
      });
      setSubmitted(true);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not submit feedback.",
      );
    }
  }

  return (
    <main className="mx-auto max-w-lg space-y-6 px-6 py-12">
      <header className="border-b border-slate-200 pb-4">
        <Link
          href="/"
          className="text-xs font-medium text-slate-600 hover:text-slate-900"
        >
          ← StayOS
        </Link>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight">
          Stay Feedback
        </h1>
      </header>

      {error && (
        <p
          role="alert"
          className="rounded-md bg-red-50 px-4 py-3 text-sm text-red-700"
        >
          {error}
        </p>
      )}

      {loading ? (
        <p className="text-sm text-slate-500">Verifying feedback link...</p>
      ) : submitted ? (
        <section className="rounded-lg border border-emerald-200 bg-emerald-50 p-5 text-sm text-emerald-900">
          Thank you for sharing your feedback! Your response has been recorded.
        </section>
      ) : ctx ? (
        <form
          onSubmit={handleSubmit}
          className="space-y-4 rounded-lg border border-slate-200 bg-white p-6"
        >
          <div>
            <h2 className="text-base font-semibold">{hotelDisplayName(ctx.hotel_name)}</h2>
            <p className="text-xs text-slate-500">
              Room {ctx.room_number} · {ctx.arrival_date} to {ctx.departure_date}
            </p>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700">
              Overall rating (1–5)
            </label>
            <div className="mt-2 flex gap-2">
              {[1, 2, 3, 4, 5].map((score) => (
                <button
                  key={score}
                  type="button"
                  onClick={() => setRating(score)}
                  className={`rounded-md border px-3 py-1.5 text-sm font-medium ${
                    rating === score
                      ? "border-slate-900 bg-slate-900 text-white"
                      : "border-slate-300 bg-white text-slate-700 hover:bg-slate-100"
                  }`}
                >
                  {score}
                </button>
              ))}
            </div>
          </div>

          <div>
            <label
              htmlFor="fb-comment"
              className="block text-xs font-medium text-slate-700"
            >
              Comments (optional)
            </label>
            <textarea
              id="fb-comment"
              rows={3}
              maxLength={1000}
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              placeholder="How was your stay?"
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
          </div>

          <button
            type="submit"
            className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
          >
            Submit feedback
          </button>
        </form>
      ) : null}
    </main>
  );
}

export default function FeedbackPage() {
  return (
    <Suspense
      fallback={<p className="p-6 text-sm text-slate-500">Loading...</p>}
    >
      <PublicFeedbackForm />
    </Suspense>
  );
}
