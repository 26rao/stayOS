import Link from "next/link";

import {
  IconBarChart,
  IconBed,
  IconBell,
  IconCalendar,
  IconShield,
  IconSparkles,
} from "@/components/ui/icons";
import { Badge, Card } from "@/components/ui/primitives";

const CAPABILITIES = [
  {
    audience: "For Guests",
    title: "Frictionless booking & QR stay concierge",
    description:
      "Real-time room availability without account walls, instant QR check-in access, dining orders, housekeeping requests, and grounded AI assistance.",
    icon: IconSparkles,
    badge: "Experience-First",
  },
  {
    audience: "For Property Owners",
    title: "Revenue intelligence & verified governance",
    description:
      "Live occupancy, ADR, RevPAR, satisfaction ratings, stock alerts, and audited AI policy controls backed by PostgreSQL transactions.",
    icon: IconBarChart,
    badge: "Insights-First",
  },
  {
    audience: "For Managers & Staff",
    title: "Role-scoped department workspaces",
    description:
      "Dedicated front-desk, culinary, housekeeping, and maintenance queues synced over WebSockets for fast shift execution.",
    icon: IconBell,
    badge: "Work-First",
  },
];

export default function HomePage() {
  return (
    <div className="min-h-screen bg-ivory text-ink">
      {/* Top Public Navigation */}
      <header className="sticky top-0 z-30 border-b border-border-warm bg-surface/95 backdrop-blur-xs">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-5 py-3.5 sm:px-8">
          <Link href="/" className="flex items-center gap-2.5">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-forest text-sm font-semibold text-white">
              S
            </span>
            <span className="text-base font-semibold tracking-tight text-ink">
              StayOS
            </span>
          </Link>

          <nav
            aria-label="Primary navigation"
            className="hidden items-center gap-6 text-sm font-medium text-ink-muted md:flex"
          >
            <a href="#capabilities" className="hover:text-ink">
              Platform
            </a>
            <a href="#workflow" className="hover:text-ink">
              Operations Flow
            </a>
            <Link href="/guest/access" className="hover:text-ink">
              Guest QR Access
            </Link>
          </nav>

          <div className="flex items-center gap-2.5">
            <Link
              href="/login"
              className="hidden h-9 items-center whitespace-nowrap rounded-lg border border-border-warm bg-surface px-3.5 text-xs font-medium text-ink transition-colors hover:bg-ivory sm:inline-flex sm:text-sm"
            >
              Staff &amp; Owner Sign In
            </Link>
            <Link
              href="/booking/banyan-courtyard-demo"
              className="inline-flex h-9 items-center whitespace-nowrap rounded-lg bg-forest px-4 text-xs font-medium text-white transition-colors hover:bg-forest-hover sm:text-sm"
            >
              Book a Stay
            </Link>
          </div>
        </div>
      </header>

      <main>
        {/* Hero */}
        <section className="mx-auto grid max-w-6xl items-center gap-10 px-5 py-14 sm:px-8 lg:grid-cols-12 lg:py-20">
          <div className="lg:col-span-7">
            <Badge variant="gold">Hospitality Operations Platform</Badge>
            <h1 className="mt-4 text-3xl font-semibold tracking-tight text-ink sm:text-5xl sm:leading-[1.1]">
              Intelligent hospitality. Automated operations.
            </h1>
            <p className="mt-4 max-w-xl text-base leading-relaxed text-ink-muted sm:text-lg">
              StayOS connects direct guest reservations, QR stay services, and
              human-confirmed AI assistance with real-time housekeeping,
              kitchen, and executive property analytics.
            </p>

            <div className="mt-7 flex flex-wrap items-center gap-3">
              <Link
                href="/booking/banyan-courtyard-demo"
                className="inline-flex h-11 items-center justify-center rounded-lg bg-forest px-6 text-sm font-medium text-white shadow-xs transition-colors hover:bg-forest-hover"
              >
                Book a Stay
              </Link>
              <Link
                href="/login"
                className="inline-flex h-11 items-center justify-center rounded-lg border border-border-warm bg-surface px-5 text-sm font-medium text-ink transition-colors hover:bg-ivory"
              >
                Staff &amp; Owner Sign In
              </Link>
            </div>

            <div className="mt-8 flex flex-wrap gap-6 border-t border-border-warm pt-6 text-xs text-ink-muted">
              <span className="flex items-center gap-2">
                <IconCalendar className="h-4 w-4 text-forest" />
                Zero-overlap booking locks
              </span>
              <span className="flex items-center gap-2">
                <IconShield className="h-4 w-4 text-forest" />
                Server-enforced role workspaces
              </span>
              <span className="flex items-center gap-2">
                <IconBed className="h-4 w-4 text-forest" />
                Live QR guest service portal
              </span>
            </div>
          </div>

          {/* Grounded Product Architecture Preview */}
          <div id="workflow" className="lg:col-span-5">
            <Card className="overflow-hidden border-forest/15">
              <div className="flex items-center justify-between bg-forest px-5 py-3.5 text-white">
                <div>
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-gold">
                    Connected Stay Lifecycle
                  </p>
                  <p className="text-sm font-semibold">
                    The Banyan Courtyard (Demo)
                  </p>
                </div>
                <span className="rounded-full bg-white/15 px-2.5 py-0.5 text-[11px] font-medium">
                  Live Demo
                </span>
              </div>
              <div className="space-y-3 p-5 text-sm">
                <div className="rounded-lg border border-border-warm bg-ivory/70 p-3.5">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-semibold text-forest">
                      1. Guest Experience
                    </span>
                    <span className="text-ink-muted">Public &amp; QR</span>
                  </div>
                  <p className="mt-1 text-xs leading-relaxed text-ink-muted">
                    Browse live rooms, confirm stays with instant booking
                    references, or chat with the policy-grounded stay concierge.
                  </p>
                </div>
                <div className="rounded-lg border border-border-warm bg-ivory/70 p-3.5">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-semibold text-forest">
                      2. Department Dispatch
                    </span>
                    <span className="text-ink-muted">WebSockets + Outbox</span>
                  </div>
                  <p className="mt-1 text-xs leading-relaxed text-ink-muted">
                    Confirmed orders and service requests notify kitchen,
                    housekeeping, and maintenance queues automatically.
                  </p>
                </div>
                <div className="rounded-lg border border-border-warm bg-ivory/70 p-3.5">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-semibold text-forest">
                      3. Executive Intelligence
                    </span>
                    <span className="text-ink-muted">Owner &amp; Manager</span>
                  </div>
                  <p className="mt-1 text-xs leading-relaxed text-ink-muted">
                    Track occupancy, ADR, RevPAR, overdue SLAs, and low-stock
                    thresholds with strict multi-tenant isolation.
                  </p>
                </div>
              </div>
            </Card>
          </div>
        </section>

        {/* Capabilities */}
        <section
          id="capabilities"
          className="border-t border-border-warm bg-surface py-14 sm:py-16"
        >
          <div className="mx-auto max-w-6xl px-5 sm:px-8">
            <div className="max-w-2xl">
              <p className="text-xs font-semibold uppercase tracking-wider text-gold">
                Purpose-Built Experiences
              </p>
              <h2 className="mt-2 text-2xl font-semibold tracking-tight text-ink sm:text-3xl">
                Three workspaces, one transactional backbone
              </h2>
              <p className="mt-2 text-sm text-ink-muted">
                Every interface is tailored to the person using it—never a
                single generic dashboard forced onto guests, owners, and staff.
              </p>
            </div>

            <div className="mt-8 grid gap-5 md:grid-cols-3">
              {CAPABILITIES.map((cap) => {
                const Icon = cap.icon;
                return (
                  <Card key={cap.title} className="p-6">
                    <div className="flex items-center justify-between">
                      <span className="flex h-10 w-10 items-center justify-center rounded-lg bg-forest-soft text-forest">
                        <Icon className="h-5 w-5" />
                      </span>
                      <Badge variant="neutral">{cap.badge}</Badge>
                    </div>
                    <p className="mt-4 text-xs font-semibold uppercase tracking-wider text-gold">
                      {cap.audience}
                    </p>
                    <h3 className="mt-1 text-base font-semibold text-ink">
                      {cap.title}
                    </h3>
                    <p className="mt-2 text-sm leading-relaxed text-ink-muted">
                      {cap.description}
                    </p>
                  </Card>
                );
              })}
            </div>
          </div>
        </section>
      </main>

      <footer className="border-t border-border-warm bg-ivory py-8">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-5 text-xs text-ink-muted sm:px-8">
          <div className="flex items-center gap-2">
            <span className="font-semibold text-ink">StayOS</span>
            <span>· Independent Hotel Operations &amp; Guest Experience</span>
          </div>
          <div className="flex flex-wrap items-center gap-5">
            <Link href="/booking/banyan-courtyard-demo" className="hover:text-ink">
              Book Demo Property
            </Link>
            <Link href="/guest/access" className="hover:text-ink">
              Guest QR Access
            </Link>
            <Link href="/login" className="hover:text-ink">
              Staff &amp; Owner Sign In
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
