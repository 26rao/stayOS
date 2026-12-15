"use client";

import Link from "next/link";

import { AuthenticatedShell } from "@/components/shell/AuthenticatedShell";
import {
  IconBed,
  IconBell,
  IconCalendar,
  IconClipboardList,
  IconPackage,
  IconUtensils,
} from "@/components/ui/icons";
import { Badge, Card } from "@/components/ui/primitives";
import { useAuth } from "@/lib/auth";

const MANAGER_SURFACES = [
  {
    title: "Reservations & Front Desk",
    description:
      "Review arrivals, departures, check-ins, guest QR credentials, and guest folio checkout.",
    href: "/staff/reservations",
    icon: IconCalendar,
    badge: "Shift Ops",
  },
  {
    title: "Rooms & Readiness",
    description:
      "Track clean, dirty, and out-of-service rooms across all floors in real time.",
    href: "/owner/rooms",
    icon: IconBed,
    badge: "Readiness",
  },
  {
    title: "Department Tasks & Escalations",
    description:
      "Assign housekeeping and maintenance work and resolve overdue service queues.",
    href: "/staff/tasks",
    icon: IconClipboardList,
    badge: "Housekeeping & Maint.",
  },
  {
    title: "Kitchen Preparation Queue",
    description:
      "Monitor incoming guest food orders and coordinate culinary dispatch.",
    href: "/staff/kitchen",
    icon: IconUtensils,
    badge: "Culinary",
  },
  {
    title: "Low-Stock Visibility",
    description:
      "Inspect pantry stock levels and low-stock thresholds (read-only operational view).",
    href: "/owner/inventory",
    icon: IconPackage,
    badge: "Read-Only",
  },
  {
    title: "Operational Notifications",
    description:
      "Monitor automated escalations, arrival reminders, and low-stock alerts.",
    href: "/owner/automation",
    icon: IconBell,
    badge: "Alerts",
  },
];

export default function ManagerHubPage() {
  const { activeMembership } = useAuth();

  return (
    <AuthenticatedShell
      title="Operations Hub"
      subtitle="Hotel manager control center for daily arrivals, room readiness, and department workload."
      allowedRoles={["owner", "manager"]}
    >
      <div className="space-y-6">
        <Card className="border-forest/15 bg-forest p-6 text-white">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <p className="text-xs font-semibold uppercase tracking-wider text-gold">
                Work-First Property Control
              </p>
              <h2 className="mt-1 text-xl font-semibold">
                {activeMembership?.hotel_name ?? "Active Property"}
              </h2>
              <p className="mt-1 max-w-2xl text-sm text-white/75">
                Coordinate front desk, housekeeping, maintenance, and kitchen
                workflows. Executive financial analytics and AI knowledge
                governance remain restricted to the property owner.
              </p>
            </div>
            <Badge variant="gold">Manager Role Active</Badge>
          </div>
        </Card>

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {MANAGER_SURFACES.map((surface) => {
            const Icon = surface.icon;
            return (
              <Link key={surface.href} href={surface.href} className="group">
                <Card className="flex h-full flex-col justify-between p-5 transition-all group-hover:border-forest/40 group-hover:shadow-md">
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-forest-soft text-forest">
                        <Icon className="h-4 w-4" />
                      </span>
                      <Badge variant="neutral">{surface.badge}</Badge>
                    </div>
                    <h3 className="mt-4 text-base font-semibold text-ink group-hover:text-forest">
                      {surface.title}
                    </h3>
                    <p className="mt-1.5 text-sm leading-relaxed text-ink-muted">
                      {surface.description}
                    </p>
                  </div>
                  <span className="mt-4 text-xs font-semibold text-forest">
                    Open workspace →
                  </span>
                </Card>
              </Link>
            );
          })}
        </div>
      </div>
    </AuthenticatedShell>
  );
}
