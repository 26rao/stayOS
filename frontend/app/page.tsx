import Image from "next/image";
import Link from "next/link";

import { MarketingMotion } from "@/components/marketing/MarketingMotion";
import { IconBarChart, IconBed, IconBell, IconCalendar, IconSparkles } from "@/components/ui/icons";

const bookingPath = "/booking/banyan-courtyard-demo";

const CAPABILITIES = [
  { title: "Direct booking and guest services", description: "Guests can compare nightly rates, book a room and request service from their phones once checked in.", icon: IconBed },
  { title: "A clear plan for every shift", description: "Front desk, kitchen, housekeeping and maintenance each have their own live queue.", icon: IconBell },
  { title: "A clearer view of the business", description: "See occupancy, revenue, guest feedback and the daily work behind those numbers.", icon: IconBarChart },
];

const JOURNEY = [
  { title: "Book direct", description: "Choose dates and find a room with live availability.", icon: IconCalendar },
  { title: "Settle in", description: "Use your stay credential to open dining, hotel information and service requests.", icon: IconBed },
  { title: "Ask as you go", description: "Find answers in the hotel guide or ask the concierge for help during your stay.", icon: IconSparkles },
];

const PREVIEWS = [
  { title: "Owner overview", image: "/demo/owner-overview.webp", alt: "StayOS owner dashboard showing revenue, occupancy and operational alerts" },
  { title: "Manager shift hub", image: "/demo/manager-hub.webp", alt: "StayOS manager workspace showing room readiness and department workloads" },
];

export default function HomePage() {
  return (
    <MarketingMotion>
      <header className="sticky top-0 z-30 border-b border-border-warm bg-ivory">
        <div className="mx-auto flex min-h-16 max-w-7xl items-center justify-between gap-3 px-5 sm:px-8 lg:px-12">
          <Link href="/" className="flex shrink-0 items-center gap-2.5 font-semibold tracking-tight">
            <span aria-hidden="true" className="grid size-8 place-items-center rounded-control bg-forest font-editorial text-lg text-white">S</span>
            StayOS
          </Link>
          <nav aria-label="Primary navigation" className="hidden gap-7 text-sm font-medium text-ink-muted lg:flex">
            <a href="#capabilities" className="hover:text-ink">Platform</a>
            <a href="#workflow" className="hover:text-ink">Guest journey</a>
            <a href="#previews" className="hover:text-ink">Product preview</a>
          </nav>
          <div className="flex items-center gap-3 sm:gap-5">
            <Link href="/login" className="hidden py-2 text-sm font-medium hover:underline sm:inline">Staff &amp; Owner Sign In</Link>
            <Link href={bookingPath} className="inline-flex min-h-10 items-center rounded-control bg-forest px-4 text-sm font-medium text-white hover:bg-forest-hover">Book a Stay</Link>
          </div>
        </div>
      </header>

      <main>
        <section className="bg-forest text-white">
          <div className="mx-auto grid max-w-7xl items-center gap-8 px-5 pb-5 pt-11 sm:px-8 lg:grid-cols-[0.9fr_1.1fr] lg:gap-12 lg:px-12 lg:py-14">
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-gold">For independent hotels</p>
              <h1 data-hero-reveal className="mt-5 max-w-xl text-balance font-editorial text-[clamp(2.6rem,5vw,4.5rem)] leading-[1.05] tracking-[-0.04em]">
                Intelligent hospitality. Automated operations.
              </h1>
              <p data-hero-reveal className="mt-5 max-w-md text-base leading-relaxed text-white/80 sm:text-lg">
                Give guests a direct way to book and get help, and give your team one place to run the hotel.
              </p>
              <div className="mt-7 flex flex-wrap items-center gap-x-5 gap-y-2">
                <Link href={bookingPath} className="inline-flex min-h-11 items-center rounded-control bg-gold px-5 text-sm font-semibold text-ink hover:bg-[#C4AA76]">Book a Stay <span aria-hidden="true" className="ml-3">↗</span></Link>
                <Link href="/login" className="py-3 text-sm font-medium underline decoration-white/35 underline-offset-4 hover:decoration-white">Staff &amp; Owner Sign In</Link>
              </div>
            </div>
            <figure>
              <div className="relative aspect-[4/3] overflow-hidden rounded-panel bg-forest-hover sm:aspect-[3/2] lg:aspect-[5/4]">
                <Image data-hero-image src="/demo/banyan-courtyard.webp" alt="Illustration of a banyan tree shading an arched courtyard and reflecting pool" fill preload sizes="(min-width: 1024px) 53vw, 100vw" className="object-cover" />
              </div>
              <figcaption className="mt-3 text-right text-xs text-white/70">The Banyan Courtyard · Fictional property illustration</figcaption>
            </figure>
          </div>
        </section>

        <section id="capabilities" className="mx-auto max-w-7xl scroll-mt-20 px-5 py-14 sm:px-8 lg:px-12 lg:py-20">
          <h2 className="max-w-xl text-balance font-editorial text-3xl leading-tight tracking-tight sm:text-5xl">Built around the people who make a stay.</h2>
          <div data-scroll-reveal className="mt-8 grid gap-px overflow-hidden rounded-panel border border-border-warm bg-border-warm md:grid-cols-3">
            {CAPABILITIES.map(({ title, description, icon: Icon }) => (
              <article key={title} className="bg-surface p-6 lg:p-8">
                <Icon className="size-6 text-forest" />
                <h3 className="mt-5 text-lg font-semibold">{title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-ink-muted">{description}</p>
              </article>
            ))}
          </div>
        </section>

        <section id="workflow" className="scroll-mt-20 border-y border-border-warm bg-surface">
          <div className="mx-auto grid max-w-7xl gap-8 px-5 py-14 sm:px-8 lg:grid-cols-[0.85fr_1.15fr] lg:gap-16 lg:px-12 lg:py-20">
            <div>
              <h2 className="text-balance font-editorial text-3xl leading-tight tracking-tight sm:text-5xl">From finding a room to feeling at home.</h2>
              <Link href="/guest/access" className="mt-5 inline-flex min-h-11 items-center text-sm font-semibold text-forest underline underline-offset-4">Already checked in? Open guest access</Link>
            </div>
            <ol data-scroll-reveal className="divide-y divide-border-warm border-y border-border-warm">
              {JOURNEY.map(({ title, description, icon: Icon }) => (
                <li key={title} className="flex items-start gap-4 py-5">
                  <span className="grid size-10 shrink-0 place-items-center rounded-control bg-forest-soft text-forest"><Icon className="size-5" /></span>
                  <div>
                    <h3 className="font-semibold">{title}</h3>
                    <p className="mt-1 text-sm leading-relaxed text-ink-muted">{description}</p>
                  </div>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section id="previews" className="mx-auto max-w-7xl scroll-mt-20 px-5 py-14 sm:px-8 lg:px-12 lg:py-20">
          <h2 className="font-editorial text-3xl leading-tight tracking-tight sm:text-5xl">Inside StayOS.</h2>
          <p className="mt-3 text-sm text-ink-muted">Screens from the app using synthetic demo records.</p>
          <div data-scroll-reveal className="mt-7 grid gap-5 lg:grid-cols-2">
            {PREVIEWS.map(({ title, image, alt }) => (
              <figure key={title} className="overflow-hidden rounded-panel border border-border-warm bg-white">
                <div className="relative aspect-[8/5] bg-forest-soft">
                  <Image src={image} alt={alt} fill sizes="(min-width: 1024px) 46vw, 100vw" className="object-cover object-top" />
                </div>
                <figcaption className="border-t border-border-warm px-4 py-3.5 text-sm font-semibold">{title}</figcaption>
              </figure>
            ))}
          </div>
        </section>
      </main>

      <footer className="border-t border-white/15 bg-forest text-white">
        <div className="mx-auto flex max-w-7xl flex-wrap justify-between gap-5 px-5 py-8 sm:px-8 lg:px-12">
          <Link href="/" className="font-semibold">StayOS</Link>
          <nav aria-label="Footer" className="flex flex-wrap gap-x-5 gap-y-2 text-sm text-white/80">
            <Link href={bookingPath} className="hover:text-white">Book a Stay</Link>
            <Link href="/guest/access" className="hover:text-white">Guest access</Link>
            <Link href="/login" className="hover:text-white">Staff &amp; Owner Sign In</Link>
          </nav>
        </div>
      </footer>
    </MarketingMotion>
  );
}
