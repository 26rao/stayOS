"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";

import {
  IconAlertTriangle,
  IconBuilding,
  IconShield,
} from "@/components/ui/icons";
import { Badge, Button, Card } from "@/components/ui/primitives";
import {
  canRoleAccessPath,
  getDefaultRouteForRole,
  normalizeRole,
  ROLE_LABELS,
  useAuth,
} from "@/lib/auth";

function safeNextPath(raw: string | null): string | null {
  if (!raw || !raw.startsWith("/") || raw.startsWith("//")) return null;
  if (raw.startsWith("/login")) return null;
  return raw;
}

export default function LoginPage() {
  const router = useRouter();
  const { status, activeRole, activeMembership, signIn, signOut } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [nextParam, setNextParam] = useState<string | null>(null);
  const [expiredNotice, setExpiredNotice] = useState(false);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    setNextParam(safeNextPath(params.get("next")));
    setExpiredNotice(params.get("expired") === "1");
  }, []);

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const { me, landingPath } = await signIn(email.trim(), password);
      const firstRole = normalizeRole(me.memberships[0]?.role);
      const target =
        nextParam && firstRole && canRoleAccessPath(firstRole, nextParam)
          ? nextParam
          : landingPath;
      router.replace(target);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign-in failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="min-h-screen bg-ivory text-ink">
      <div className="mx-auto grid min-h-screen max-w-6xl lg:grid-cols-12">
        {/* Brand & Security Context Panel */}
        <section className="flex flex-col justify-between bg-forest px-8 py-10 text-white lg:col-span-5 lg:px-12 lg:py-14">
          <div>
            <Link href="/" className="inline-flex items-center gap-2.5">
              <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-white text-base font-semibold text-forest">
                S
              </span>
              <span className="text-base font-semibold tracking-tight">
                StayOS
              </span>
            </Link>

            <p className="mt-10 text-xs font-semibold uppercase tracking-widest text-gold">
              Staff &amp; Executive Access
            </p>
            <h1 className="mt-3 text-3xl font-semibold tracking-tight text-white">
              Intelligent hospitality. Automated operations.
            </h1>
            <p className="mt-4 text-sm leading-relaxed text-white/75">
              Sign in with your Supabase Auth credentials. StayOS resolves your
              verified hotel membership and routes you directly to your
              authorized workspace.
            </p>
          </div>

          <div className="mt-10 space-y-4 border-t border-white/15 pt-6 text-xs text-white/75">
            <div className="flex items-start gap-2.5">
              <IconShield className="mt-0.5 h-4 w-4 shrink-0 text-gold" />
              <p>
                Role-based permissions and tenant isolation are enforced on the
                server. Self-registration is disabled.
              </p>
            </div>
            <div className="flex items-start gap-2.5">
              <IconBuilding className="mt-0.5 h-4 w-4 shrink-0 text-gold" />
              <p>
                Visiting as a hotel guest?{" "}
                <Link
                  href="/guest/access"
                  className="font-medium text-gold underline-offset-2 hover:underline"
                >
                  Open Guest QR Access
                </Link>
              </p>
            </div>
          </div>
        </section>

        {/* Sign-in Form Panel */}
        <section className="flex flex-col justify-center px-6 py-12 sm:px-12 lg:col-span-7">
          <div className="mx-auto w-full max-w-md">
            <Link
              href="/"
              className="text-sm font-medium text-ink-muted hover:text-ink"
            >
              ← Back to StayOS
            </Link>

            <div className="mt-6">
              <h2 className="text-2xl font-semibold tracking-tight text-ink">
                Staff &amp; Owner Sign In
              </h2>
              <p className="mt-1 text-sm text-ink-muted">
                Enter your assigned property email and password to continue.
              </p>
            </div>

            {expiredNotice && (
              <div
                role="status"
                className="mt-5 flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-900"
              >
                <IconAlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-700" />
                <span>Your session expired. Please sign in again.</span>
              </div>
            )}

            {status === "authenticated" && activeRole && activeMembership && (
              <Card className="mt-5 border-forest/20 bg-forest-soft/50 p-4">
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <p className="text-xs font-medium text-ink-muted">
                      Active session verified
                    </p>
                    <p className="mt-0.5 text-sm font-semibold text-ink">
                      {activeMembership.hotel_name}
                    </p>
                  </div>
                  <Badge variant="forest">{ROLE_LABELS[activeRole]}</Badge>
                </div>
                <div className="mt-3 flex flex-wrap gap-2">
                  <Link
                    href={getDefaultRouteForRole(activeRole)}
                    className="inline-flex h-9 items-center rounded-lg bg-forest px-3.5 text-xs font-medium text-white hover:bg-forest-hover"
                  >
                    Continue to workspace
                  </Link>
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={signOut}
                  >
                    Sign out
                  </Button>
                </div>
              </Card>
            )}

            <Card className="mt-6 p-6 sm:p-7">
              <form onSubmit={handleSubmit} className="space-y-4">
                <div>
                  <label
                    htmlFor="email"
                    className="block text-sm font-medium text-ink"
                  >
                    Email
                  </label>
                  <input
                    id="email"
                    type="email"
                    required
                    autoComplete="email"
                    placeholder="name@property.com"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    className="mt-1.5 h-10 w-full rounded-lg border border-border-warm bg-surface px-3 text-sm text-ink placeholder:text-ink-muted/60 focus:border-forest focus:outline-none"
                  />
                </div>

                <div>
                  <label
                    htmlFor="password"
                    className="block text-sm font-medium text-ink"
                  >
                    Password
                  </label>
                  <input
                    id="password"
                    type="password"
                    required
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    className="mt-1.5 h-10 w-full rounded-lg border border-border-warm bg-surface px-3 text-sm text-ink focus:border-forest focus:outline-none"
                  />
                </div>

                {error && (
                  <p
                    role="alert"
                    className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700"
                  >
                    {error}
                  </p>
                )}

                <Button
                  type="submit"
                  disabled={loading}
                  className="w-full"
                >
                  {loading ? "Verifying workspace..." : "Sign in"}
                </Button>
              </form>
            </Card>
          </div>
        </section>
      </div>
    </main>
  );
}
