"use client";

import { useState } from "react";

import { Button, Card } from "@/components/ui/primitives";

export type BookingPoint = { date: string; bookings: number; cancelled: number };

const dayLabel = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", timeZone: "UTC" });
const monthLabel = new Intl.DateTimeFormat("en-IN", { month: "short", year: "2-digit", timeZone: "UTC" });

function groupByMonth(points: BookingPoint[]) {
  const groups = new Map<string, BookingPoint>();
  for (const point of points) {
    const date = `${point.date.slice(0, 7)}-01`;
    const group = groups.get(date) ?? { date, bookings: 0, cancelled: 0 };
    group.bookings += point.bookings;
    group.cancelled += point.cancelled;
    groups.set(date, group);
  }
  return Array.from(groups.values());
}

export function BookingTrend({ points, days }: { points?: BookingPoint[]; days: number }) {
  const [series, setSeries] = useState<"bookings" | "cancelled">("bookings");
  const [selectedDate, setSelectedDate] = useState<string>();
  const byMonth = days > 45;
  const data = byMonth ? groupByMonth(points ?? []) : points ?? [];
  const peak = Math.max(1, ...data.map((point) => point[series]));
  const selected = data.find((point) => point.date === selectedDate) ?? data.at(-1);
  const format = byMonth ? monthLabel : dayLabel;
  const label = (date: string) => format.format(new Date(date));

  return (
    <Card className="min-w-0 p-5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="font-semibold text-ink">Booking trends</h2>
          <p className="mt-1 text-xs text-ink-muted">By booking date · {byMonth ? "Monthly" : "Daily"}</p>
        </div>
        {data.length > 0 && <div aria-label="Booking trend metric" className="flex gap-1">
          <Button type="button" size="sm" variant={series === "bookings" ? "primary" : "secondary"} aria-pressed={series === "bookings"} onClick={() => setSeries("bookings")}>All bookings</Button>
          <Button type="button" size="sm" variant={series === "cancelled" ? "primary" : "secondary"} aria-pressed={series === "cancelled"} onClick={() => setSeries("cancelled")}>Now cancelled</Button>
        </div>}
      </div>
      {selected ? <>
        <p aria-live="polite" className="mt-5 text-sm text-ink-muted">
          <strong className="font-semibold text-ink">{label(selected.date)}</strong> · {selected.bookings} bookings · {selected.cancelled} now cancelled
        </p>
        <div className="mt-2 overflow-x-auto px-1 pb-2">
          <div className="flex h-32 min-w-min items-end gap-2 border-b border-border-warm" role="group" aria-label="Booking periods">
            {data.map((point) => (
              <button type="button" key={point.date} aria-pressed={selected.date === point.date}
                onClick={() => setSelectedDate(point.date)}
                aria-label={`${label(point.date)}: ${point[series]} ${series === "bookings" ? "bookings" : "now cancelled"}`}
                className="flex h-full min-w-11 flex-1 flex-col justify-end gap-2 rounded-control p-1 hover:bg-ivory"
              >
                <span aria-hidden="true" className={`block rounded-t-control ${selected.date === point.date ? "bg-forest" : "bg-forest/40"}`} style={{ height: `${Math.max(2, point[series] * 82 / peak)}%` }} />
                <span aria-hidden="true" className="whitespace-nowrap text-[10px] text-ink-muted">{label(point.date)}</span>
              </button>
            ))}
          </div>
        </div>
      </> : <p className="mt-5 text-sm text-ink-muted">{points ? "No bookings were created in this period." : "Booking trends are unavailable from this server."}</p>}
    </Card>
  );
}
