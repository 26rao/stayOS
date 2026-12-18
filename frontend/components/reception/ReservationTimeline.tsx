import { useState } from "react";

import { IconChevronLeft, IconChevronRight } from "@/components/ui/icons";
import { Button, Card, ErrorBanner, Skeleton } from "@/components/ui/primitives";

export interface DeskRoom {
  id: string;
  number: string;
  type_id: string;
  room_type_name: string;
  operational_status: "ready" | "dirty" | "out_of_service";
}

export interface DeskReservation {
  id: string;
  booking_reference: string;
  group_booking_reference?: string | null;
  guest_name: string;
  room_id: string;
  room_number: string;
  room_type_name: string;
  arrival_date: string;
  departure_date: string;
  guests_count: number;
  status: "confirmed" | "checked_in" | "checked_out" | "cancelled";
  estimated_total_paise: number;
  stay_id: string | null;
  check_in_eligibility?: CheckInEligibility | null;
}

export const eligibilityLabels = {
  ready: "Ready for check-in",
  arrival_not_reached: "Arrival date not reached",
  stay_window_ended: "Stay window ended",
  room_occupied: "Room occupied",
  cleaning_required: "Cleaning required",
  maintenance_unavailable: "Maintenance unavailable",
  already_checked_in: "Already checked in",
  reservation_closed: "Reservation closed",
};

type CheckInEligibility = keyof typeof eligibilityLabels;

const roomLabels: Record<DeskRoom["operational_status"], string> = {
  ready: "Ready",
  dirty: "Cleaning required",
  out_of_service: "Out of service",
};

const statusStyles = {
  confirmed: { label: "Confirmed", style: "border-[#cfb77e] bg-[#f9efd6] text-[#533f13]" },
  checked_in: { label: "Checked in", style: "border-forest bg-forest text-white" },
  checked_out: { label: "Checked out", style: "border-[#b3c8be] bg-[#e6eeea] text-forest" },
  cancelled: { label: "Cancelled", style: "border-dashed border-[#b68c8b] bg-[#faf1f0] text-[#773631]" },
};

const dateLabel = new Intl.DateTimeFormat("en-IN", { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" });
const columns = "minmax(9rem, 1.15fr) repeat(7, minmax(6.15rem, 1fr))";

function roomBars(reservations: DeskReservation[], days: string[]) {
  const laneEnds: number[] = [];
  return reservations
    .map((reservation) => {
      const start = days.findIndex((day) => day >= reservation.arrival_date);
      const end = days.findIndex((day) => day >= reservation.departure_date);
      return { reservation, start, end: end === -1 ? days.length : end };
    })
    .filter(({ start, end }) => start >= 0 && end > start)
    .sort((a, b) => a.start - b.start || b.end - a.end)
    .map((bar) => {
      const free = laneEnds.findIndex((end) => end <= bar.start);
      const lane = free < 0 ? laneEnds.length : free;
      laneEnds[lane] = bar.end;
      return { ...bar, lane };
    });
}

interface TimelineProps {
  rooms: DeskRoom[];
  reservations?: DeskReservation[];
  days: string[];
  today: string;
  selectedDay: string;
  error?: string;
  onNavigate: (offset: number) => void;
  onToday: () => void;
  onDate: (day: string) => void;
  onInspect: (reservation: DeskReservation) => void;
  onRetry: () => void;
}

export function ReservationTimeline({ rooms, reservations, days, today, selectedDay, error, onNavigate, onToday, onDate, onInspect, onRetry }: TimelineProps) {
  const [category, setCategory] = useState("");
  const categories = Array.from(new Map(rooms.map((room) => [room.type_id, room.room_type_name])));
  const visibleRooms = rooms.filter((room) => !category || room.type_id === category);
  const visibleRoomIds = new Set(visibleRooms.map((room) => room.id));
  const visibleReservations = reservations?.filter((reservation) => visibleRoomIds.has(reservation.room_id)) ?? [];
  const operational = visibleReservations.filter((reservation) => reservation.status !== "cancelled");

  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border-warm px-4 py-4 sm:px-5">
        <div>
          <h2 className="font-semibold text-ink">Reservation calendar</h2>
          <p className="mt-1 text-xs text-ink-muted">Bars cover reserved nights. Readiness reflects the room’s current condition.</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select aria-label="Room category" value={category} onChange={(event) => setCategory(event.target.value)} className="h-8 rounded-control border border-border-warm bg-white px-2 text-xs">
            <option value="">All room categories</option>
            {categories.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
          </select>
          <div className="flex gap-1">
            <Button type="button" size="sm" variant="secondary" aria-label="Previous seven days" onClick={() => onNavigate(-7)}><IconChevronLeft /></Button>
            <Button type="button" size="sm" variant="secondary" onClick={onToday}>Today</Button>
            <Button type="button" size="sm" variant="secondary" aria-label="Next seven days" onClick={() => onNavigate(7)}><IconChevronRight /></Button>
          </div>
        </div>
      </div>
      {error ? <div className="p-4"><ErrorBanner message={error} onRetry={onRetry} /></div> : !reservations ? (
        <div className="p-4" role="status" aria-label="Loading reservation calendar"><Skeleton className="h-48 w-full" /></div>
      ) : (
        <div className="overflow-x-auto" role="region" aria-label="Room availability timeline" tabIndex={0}>
          <div className="min-w-[53rem]">
            <div className="grid border-b border-border-warm bg-ivory" style={{ gridTemplateColumns: columns }}>
              <div className="sticky left-0 z-20 border-r border-border-warm bg-ivory px-3 py-2 text-xs font-semibold text-forest">Room / readiness</div>
              {days.map((day) => {
                const arrivals = operational.filter((reservation) => reservation.arrival_date === day).length;
                const departures = operational.filter((reservation) => reservation.departure_date === day).length;
                return (
                  <button key={day} type="button" aria-pressed={selectedDay === day} onClick={() => onDate(day)}
                    className={"border-r border-border-warm px-2 py-2 text-left text-xs last:border-r-0 hover:bg-forest-soft aria-pressed:bg-forest aria-pressed:text-white " + (day === today ? "bg-forest-soft" : "")}>
                    <span className="block font-semibold">{dateLabel.format(new Date(day))}</span>
                    <span className="mt-0.5 block opacity-85">{arrivals} in · {departures} out</span>
                  </button>
                );
              })}
            </div>
            {visibleRooms.length === 0 && <p className="p-4 text-sm text-ink-muted">No rooms match this category.</p>}
            {visibleRooms.map((room) => {
              const bars = roomBars(visibleReservations.filter((reservation) => reservation.room_id === room.id), days);
              const lanes = Math.max(1, ...bars.map((bar) => bar.lane + 1));
              return (
                <div key={room.id} className="grid min-h-16 border-b border-border-warm" style={{ gridTemplateColumns: columns, gridTemplateRows: "repeat(" + lanes + ", minmax(2rem, 1fr))" }}>
                  <div style={{ gridArea: [1, 1, lanes + 1, 2].join(" / ") }} className="sticky left-0 z-10 flex flex-col justify-center border-r border-border-warm bg-white px-3 py-1.5">
                    <p className="text-xs font-semibold text-ink">{room.number} <span className="font-normal text-ink-muted">· {room.room_type_name}</span></p>
                    <p className={"mt-0.5 text-[11px] " + (room.operational_status === "ready" ? "text-forest" : "text-[#773631]")}>{roomLabels[room.operational_status]}</p>
                  </div>
                  {days.map((day, index) => <span key={day} aria-hidden style={{ gridArea: [1, index + 2, lanes + 1, index + 3].join(" / ") }} className={"border-r border-border-warm " + (day === selectedDay ? "bg-forest-soft" : day === today ? "bg-ivory" : "")} />)}
                  {bars.map(({ reservation, start, end, lane }) => {
                    const status = statusStyles[reservation.status];
                    return <button key={reservation.id} type="button" onClick={() => onInspect(reservation)}
                      style={{ gridArea: [lane + 1, start + 2, lane + 2, end + 2].join(" / ") }}
                      aria-label={"Inspect " + reservation.booking_reference + ", " + status.label + ", room " + room.number + ", " + reservation.arrival_date + " to " + reservation.departure_date}
                      className={"z-[1] mx-0.5 my-1 min-w-0 self-center truncate rounded-control border px-2 py-1 text-left text-[11px] font-semibold hover:underline focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-forest " + status.style}>
                      {reservation.booking_reference}
                    </button>;
                  })}
                </div>
              );
            })}
          </div>
        </div>
      )}
      <div className="flex flex-wrap gap-2 px-4 py-3" aria-label="Reservation status legend">
        {Object.values(statusStyles).map(({ label, style }) => <span key={label} className={"rounded-control border px-2 py-0.5 text-[11px] " + style}>{label}</span>)}
      </div>
    </Card>
  );
}
