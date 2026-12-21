import Image from "next/image";

import { Badge, Button, Card } from "@/components/ui/primitives";

export interface QuotedRoom {
  room_id: string;
  room_number: string;
  room_type_name: string;
  guests: number;
  arrival_date: string;
  departure_date: string;
  nightly_rate_paise: number;
  total_paise: number;
  extra_beds?: number;
  extra_bed_nightly_rate_paise?: number;
}

export interface BookingOption {
  kind: "group" | "extra_bed" | "split" | "flexible";
  priority: "cheapest" | "fewest_rooms" | "closest_dates" | "room_fit" | "single_transfer";
  arrival_date: string;
  departure_date: string;
  rooms: QuotedRoom[];
  total_paise: number;
}

interface OptionsProps {
  options: BookingOption[];
  selected: BookingOption | null;
  selectOption: (option: BookingOption) => void;
  showImages: boolean;
  imageForRoom: (name: string) => string | undefined;
  money: (paise: number) => string;
  disabled: boolean;
}

export function BookingOptions({ options, selected, selectOption, showImages, imageForRoom, money, disabled }: OptionsProps) {
  return <div className="space-y-3" aria-label="Available booking alternatives">
    {options.map((option) => {
      const flexible = option.kind === "flexible";
      const split = option.kind === "split";
      const label = flexible ? "Nearby dates" : split ? "Split stay" : option.kind === "extra_bed" ? "Room with an extra bed" : `${option.rooms.length}-room booking`;
      const priority = option.priority === "cheapest" ? "Lowest group total" : option.priority === "fewest_rooms" ? "Fewer rooms" : null;
      return <Card key={`${option.kind}:${option.arrival_date}:${option.rooms.map((room) => room.room_id).join(":")}`}
        className={`p-4 sm:p-5 ${selected === option ? "border-forest ring-1 ring-forest/25" : ""}`}>
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <h3 className="text-base font-semibold text-ink">{label}</h3>
            <p className="mt-1 text-xs text-ink-muted">{option.arrival_date} to {option.departure_date}</p>
          </div>
          {priority && <Badge variant="gold">{priority}</Badge>}
        </div>
        <ul className="mt-3 divide-y divide-border-warm">
          {option.rooms.map((room) => {
            const image = showImages ? imageForRoom(room.room_type_name) : undefined;
            return <li key={`${room.room_id}:${room.arrival_date}`} className="flex items-center gap-3 py-2">
              {image && <Image src={image} alt={`${room.room_type_name} room illustration`} width={64} height={48}
                className="h-12 w-16 shrink-0 rounded-control object-cover" />}
              <div className="min-w-0 flex-1">
                <p className="text-sm font-medium text-ink">{room.room_type_name}</p>
                <p className="text-xs text-ink-muted">{room.guests} {room.guests === 1 ? "guest" : "guests"} · {money(room.nightly_rate_paise)}/night</p>
                {(room.extra_beds ?? 0) > 0 && <p className="text-xs text-ink-muted">{room.extra_beds} extra bed included · {money((room.extra_beds ?? 0) * (room.extra_bed_nightly_rate_paise ?? 0))}/night</p>}
                {split && <p className="text-xs text-ink-muted">{room.arrival_date} to {room.departure_date}</p>}
              </div>
            </li>;
          })}
        </ul>
        {split && <p className="mt-2 rounded-control bg-gold-soft p-2 text-xs text-gold-ink">This option includes one room change. Ask reception about check-in and luggage between rooms.</p>}
        {!split && <p className="mt-2 text-xs text-ink-muted">{money(option.rooms.reduce((sum, room) => sum + room.nightly_rate_paise, 0))} combined per night</p>}
        <div className="mt-3 flex flex-wrap items-center justify-between gap-3 border-t border-border-warm pt-3">
          <p className="text-sm font-semibold text-ink">{money(option.total_paise)} total</p>
          <Button type="button" size="sm" variant={selected === option ? "primary" : "secondary"} disabled={disabled}
            aria-pressed={flexible ? undefined : selected === option} onClick={() => selectOption(option)}>
            {flexible ? "Use these dates" : selected === option ? "Option selected" : "Select this option"}
          </Button>
        </div>
      </Card>;
    })}
  </div>;
}
