import Link from "next/link";

export default function HomePage() {
  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col justify-center px-6 py-16">
      <p className="text-sm font-medium uppercase tracking-wider text-slate-500">
        StayOS
      </p>
      <h1 className="mt-2 text-3xl font-semibold tracking-tight">
        Hotel operations platform
      </h1>
      <p className="mt-3 text-slate-600">
        Multi-tenant operations portal for independent properties.
      </p>
      <div className="mt-6 flex flex-wrap gap-3">
        <Link
          href="/booking/banyan-courtyard-demo"
          className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800"
        >
          Public Booking
        </Link>
        <Link
          href="/login"
          className="rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100"
        >
          Staff &amp; Owner Sign In
        </Link>
        <Link
          href="/owner/rooms"
          className="rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100"
        >
          Rooms Portal
        </Link>
        <Link
          href="/staff/reservations"
          className="rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100"
        >
          Reservations Calendar
        </Link>
        <Link
          href="/guest"
          className="rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100"
        >
          Guest Portal
        </Link>
        <Link
          href="/staff/kitchen"
          className="rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100"
        >
          Kitchen Queue
        </Link>
        <Link
          href="/staff/tasks"
          className="rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100"
        >
          Staff Tasks
        </Link>
        <Link
          href="/owner/automation"
          className="rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100"
        >
          Automation &amp; Alerts
        </Link>
        <Link
          href="/owner/inventory"
          className="rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100"
        >
          Owner Inventory
        </Link>
        <Link
          href="/owner/analytics"
          className="rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100"
        >
          Owner Analytics
        </Link>
        <Link
          href="/owner/knowledge"
          className="rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-100"
        >
          Owner Knowledge
        </Link>
      </div>
    </main>
  );
}
