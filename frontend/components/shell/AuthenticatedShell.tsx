"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState, type ReactNode } from "react";

import {
  IconBarChart,
  IconBed,
  IconBell,
  IconBookOpen,
  IconBuilding,
  IconCalendar,
  IconChevronLeft,
  IconChevronRight,
  IconClipboardList,
  IconLayoutDashboard,
  IconLogOut,
  IconMenu,
  IconPackage,
  IconShield,
  IconUser,
  IconUtensils,
  IconX,
} from "@/components/ui/icons";
import { Badge, Button, Card, ErrorBanner, Skeleton } from "@/components/ui/primitives";
import { apiFetch } from "@/lib/api";
import {
  canRoleAccessPath,
  getAuthorizedNavGroups,
  getBreadcrumbs,
  getDefaultRouteForRole,
  ROLE_LABELS,
  useAuth,
  type NavItem,
  type StaffRole,
} from "@/lib/auth";
import { cn } from "@/lib/cn";
import { hotelDisplayName } from "@/lib/hotelDisplayName";

function NavIcon({
  icon,
  className = "h-4 w-4",
}: {
  icon: NavItem["icon"];
  className?: string;
}) {
  switch (icon) {
    case "dashboard":
      return <IconLayoutDashboard className={className} />;
    case "calendar":
      return <IconCalendar className={className} />;
    case "bed":
      return <IconBed className={className} />;
    case "tasks":
      return <IconClipboardList className={className} />;
    case "kitchen":
      return <IconUtensils className={className} />;
    case "inventory":
      return <IconPackage className={className} />;
    case "analytics":
      return <IconBarChart className={className} />;
    case "knowledge":
      return <IconBookOpen className={className} />;
    case "alerts":
      return <IconBell className={className} />;
  }
}

export interface AuthenticatedShellProps {
  title: string;
  subtitle?: string;
  allowedRoles?: StaffRole[];
  actions?: ReactNode;
  children: ReactNode;
}

export function AuthenticatedShell({
  title,
  subtitle,
  allowedRoles,
  actions,
  children,
}: AuthenticatedShellProps) {
  const pathname = usePathname() || "/";
  const router = useRouter();
  const {
    status,
    user,
    memberships,
    activeMembership,
    activeRole,
    error,
    setActiveHotelId,
    refreshSession,
    signOut,
  } = useAuth();

  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [notificationCount, setNotificationCount] = useState<number | null>(null);
  const signingOutRef = useRef(false);

  useEffect(() => {
    setMobileOpen(false);
    setProfileOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (signingOutRef.current) return;
    if (status === "unauthenticated" || status === "expired") {
      const suffix = status === "expired" ? "&expired=1" : "";
      router.replace(`/login?next=${encodeURIComponent(pathname)}${suffix}`);
    }
  }, [pathname, router, status]);

  const canViewNotifications =
    activeRole !== null &&
    ["owner", "manager", "reception"].includes(activeRole);

  useEffect(() => {
    let active = true;
    async function loadNotificationCount() {
      if (status !== "authenticated" || !activeMembership || !canViewNotifications) {
        setNotificationCount(null);
        return;
      }
      try {
        const res = await apiFetch<{ total: number }>(
          `/api/v1/hotels/${activeMembership.hotel_id}/notifications?limit=1`,
        );
        if (active) {
          setNotificationCount(res.total);
        }
      } catch {
        if (active) {
          setNotificationCount(null);
        }
      }
    }
    void loadNotificationCount();
    return () => {
      active = false;
    };
  }, [activeMembership, canViewNotifications, status]);

  function handleLogout() {
    signingOutRef.current = true;
    signOut();
    router.replace("/login");
  }

  if (status === "loading" || status === "unauthenticated" || status === "expired") {
    return (
      <div className="flex min-h-screen bg-ivory">
        <aside className="hidden w-64 shrink-0 border-r border-border-warm bg-surface p-4 lg:block">
          <Skeleton className="h-8 w-28" />
          <Skeleton className="mt-5 h-16 w-full" />
          <div className="mt-6 space-y-2.5">
            <Skeleton className="h-9 w-full" />
            <Skeleton className="h-9 w-full" />
            <Skeleton className="h-9 w-full" />
            <Skeleton className="h-9 w-full" />
          </div>
        </aside>
        <div className="flex-1 p-6">
          <Skeleton className="h-10 w-64" />
          <div className="mt-6 grid gap-4 md:grid-cols-3">
            <Skeleton className="h-28 w-full" />
            <Skeleton className="h-28 w-full" />
            <Skeleton className="h-28 w-full" />
          </div>
          <Skeleton className="mt-6 h-64 w-full" />
        </div>
      </div>
    );
  }

  if (status === "error") {
    return (
      <main className="mx-auto flex min-h-screen max-w-xl flex-col justify-center px-6 py-12">
        <ErrorBanner
          message={error ?? "Unable to verify your workspace session."}
          onRetry={() => void refreshSession()}
        />
        <div className="mt-4 flex gap-3">
          <Button variant="secondary" onClick={handleLogout}>
            Sign out &amp; return to login
          </Button>
        </div>
      </main>
    );
  }

  const isRouteAllowed =
    activeRole !== null &&
    canRoleAccessPath(activeRole, pathname) &&
    (!allowedRoles || allowedRoles.includes(activeRole));

  const navGroups = activeRole ? getAuthorizedNavGroups(activeRole) : [];
  const breadcrumbs = getBreadcrumbs(pathname, activeRole);

  const sidebarContent = (isMobile: boolean) => (
    <div className="flex h-full flex-col justify-between">
      <div>
        <div className="flex items-center justify-between border-b border-border-warm px-4 py-4">
          <Link
            href={activeRole ? getDefaultRouteForRole(activeRole) : "/"}
            className="flex items-center gap-2.5"
          >
            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-forest text-sm font-semibold text-white">
              S
            </span>
            {(!collapsed || isMobile) && (
              <div>
                <span className="block text-sm font-semibold tracking-tight text-ink">
                  StayOS
                </span>
                <span className="block text-[11px] font-medium uppercase tracking-wider text-gold">
                  Hospitality OS
                </span>
              </div>
            )}
          </Link>
          {isMobile ? (
            <button
              type="button"
              onClick={() => setMobileOpen(false)}
              aria-label="Close navigation menu"
              className="rounded-lg p-1.5 text-ink-muted hover:bg-ivory hover:text-ink"
            >
              <IconX className="h-5 w-5" />
            </button>
          ) : (
            <button
              type="button"
              onClick={() => setCollapsed((c) => !c)}
              aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
              className="rounded-lg p-1.5 text-ink-muted hover:bg-ivory hover:text-ink"
            >
              {collapsed ? (
                <IconChevronRight className="h-4 w-4" />
              ) : (
                <IconChevronLeft className="h-4 w-4" />
              )}
            </button>
          )}
        </div>

        {activeMembership && (!collapsed || isMobile) && (
          <div className="mx-3 mt-4 rounded-xl border border-border-warm bg-ivory/80 p-3">
            <div className="flex items-center gap-2 text-xs font-medium text-ink-muted">
              <IconBuilding className="h-3.5 w-3.5 text-forest" />
              <span className="truncate">Active property</span>
            </div>
            {memberships.length > 1 ? (
              <select
                aria-label="Active property"
                value={activeMembership.hotel_id}
                onChange={(e) => setActiveHotelId(e.target.value)}
                className="mt-1.5 w-full rounded-lg border border-border-warm bg-surface px-2.5 py-1.5 text-xs font-semibold text-ink"
              >
                {memberships.map((m) => (
                  <option key={m.hotel_id} value={m.hotel_id}>
                    {hotelDisplayName(m.hotel_name)} ({ROLE_LABELS[(m.role as StaffRole)] ?? m.role})
                  </option>
                ))}
              </select>
            ) : (
              <p className="mt-1 truncate text-sm font-semibold text-ink">
                {hotelDisplayName(activeMembership.hotel_name)}
              </p>
            )}
            {activeRole && (
              <div className="mt-2">
                <Badge variant={activeRole === "owner" ? "gold" : "forest"}>
                  {ROLE_LABELS[activeRole]}
                </Badge>
              </div>
            )}
          </div>
        )}

        <nav aria-label="Workspace navigation" className="mt-4 space-y-5 px-3">
          {navGroups.map((group) => (
            <div key={group.title}>
              {(!collapsed || isMobile) && (
                <p className="mb-1.5 px-2.5 text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  {group.title}
                </p>
              )}
              <ul className="space-y-1">
                {group.items.map((item) => {
                  const isActive =
                    pathname === item.href ||
                    pathname.startsWith(`${item.href}/`);
                  return (
                    <li key={item.href}>
                      <Link
                        href={item.href}
                        title={collapsed && !isMobile ? item.label : undefined}
                        className={cn(
                          "flex items-center gap-3 rounded-lg px-2.5 py-2 text-sm font-medium transition-colors",
                          isActive
                            ? "bg-forest text-white shadow-xs"
                            : "text-ink-muted hover:bg-ivory hover:text-ink",
                          collapsed && !isMobile && "justify-center px-2",
                        )}
                      >
                        <NavIcon icon={item.icon} className="h-4 w-4 shrink-0" />
                        {(!collapsed || isMobile) && (
                          <span className="truncate">{item.label}</span>
                        )}
                      </Link>
                    </li>
                  );
                })}
              </ul>
            </div>
          ))}
        </nav>
      </div>

      <div className="border-t border-border-warm p-3">
        {(!collapsed || isMobile) && user?.email && (
          <p className="mb-2 truncate px-2 text-xs text-ink-muted">
            {user.email}
          </p>
        )}
        <button
          type="button"
          onClick={handleLogout}
          className={cn(
            "flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm font-medium text-ink-muted transition-colors hover:bg-red-50 hover:text-red-700 cursor-pointer",
            collapsed && !isMobile && "justify-center px-2",
          )}
        >
          <IconLogOut className="h-4 w-4 shrink-0" />
          {(!collapsed || isMobile) && <span>Sign out</span>}
        </button>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-ivory text-ink">
      {/* Desktop collapsible sidebar */}
      <aside
        className={cn(
          "hidden shrink-0 border-r border-border-warm bg-surface transition-[width] duration-200 lg:block",
          collapsed ? "w-[72px]" : "w-64",
        )}
      >
        <div className="sticky top-0 h-screen overflow-y-auto">
          {sidebarContent(false)}
        </div>
      </aside>

      {/* Mobile navigation drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-forest/40 backdrop-blur-[1px]"
            onClick={() => setMobileOpen(false)}
            aria-hidden="true"
          />
          <aside
            aria-label="Mobile navigation drawer"
            className="relative z-10 h-full w-72 max-w-[85vw] border-r border-border-warm bg-surface shadow-xl"
          >
            {sidebarContent(true)}
          </aside>
        </div>
      )}

      {/* Main workspace column */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 border-b border-border-warm bg-surface/95 backdrop-blur-xs">
          <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-3 sm:px-6">
            <div className="flex min-w-0 items-center gap-3">
              <button
                type="button"
                onClick={() => setMobileOpen(true)}
                aria-label="Open navigation menu"
                className="rounded-lg border border-border-warm p-2 text-ink hover:bg-ivory lg:hidden"
              >
                <IconMenu className="h-4 w-4" />
              </button>
              <div className="min-w-0">
                <nav
                  aria-label="Breadcrumb"
                  className="flex items-center gap-1.5 text-xs text-ink-muted"
                >
                  {breadcrumbs.map((crumb, idx) => (
                    <span key={crumb.label} className="flex items-center gap-1.5">
                      {idx > 0 && <span aria-hidden="true">/</span>}
                      {crumb.href ? (
                        <Link href={crumb.href} className="hover:text-ink">
                          {crumb.label}
                        </Link>
                      ) : (
                        <span className="font-medium text-ink">{crumb.label}</span>
                      )}
                    </span>
                  ))}
                </nav>
                <div className="mt-0.5 flex flex-wrap items-center gap-2">
                  <h1 className="truncate text-lg font-semibold tracking-tight text-ink sm:text-xl">
                    {title}
                  </h1>
                  {activeMembership && (
                    <span className="hidden text-xs text-ink-muted sm:inline">
                      · {hotelDisplayName(activeMembership.hotel_name)}
                    </span>
                  )}
                </div>
              </div>
            </div>

            <div className="flex items-center gap-2 sm:gap-3">
              {actions}

              {canViewNotifications && (
                <Link
                  href="/owner/automation"
                  aria-label="Operational alerts and notifications"
                  className="relative inline-flex h-9 w-9 items-center justify-center rounded-lg border border-border-warm bg-surface text-ink-muted hover:bg-ivory hover:text-ink"
                >
                  <IconBell className="h-4 w-4" />
                  {notificationCount !== null && notificationCount > 0 && (
                    <span className="absolute -right-1 -top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-gold px-1 text-[10px] font-semibold text-white">
                      {notificationCount > 99 ? "99+" : notificationCount}
                    </span>
                  )}
                </Link>
              )}

              <div className="relative">
                <button
                  type="button"
                  onClick={() => setProfileOpen((p) => !p)}
                  aria-expanded={profileOpen}
                  aria-haspopup="menu"
                  aria-label="Account menu"
                  className="flex items-center gap-2 rounded-lg border border-border-warm bg-surface px-2.5 py-1.5 text-xs font-medium text-ink hover:bg-ivory cursor-pointer"
                >
                  <span className="flex h-6 w-6 items-center justify-center rounded-full bg-forest-soft text-forest">
                    <IconUser className="h-3.5 w-3.5" />
                  </span>
                  <span className="hidden max-w-[140px] truncate sm:inline">
                    {activeRole ? ROLE_LABELS[activeRole] : "Account"}
                  </span>
                </button>

                {profileOpen && (
                  <div
                    role="menu"
                    className="absolute right-0 mt-2 w-60 rounded-xl border border-border-warm bg-surface p-2 shadow-lg"
                  >
                    <div className="border-b border-border-warm px-2.5 py-2">
                      <p className="truncate text-xs font-semibold text-ink">
                        {user?.email || "Authenticated staff"}
                      </p>
                      <p className="mt-0.5 text-[11px] text-ink-muted">
                        {hotelDisplayName(activeMembership?.hotel_name ?? "")} ·{" "}
                        {activeRole ? ROLE_LABELS[activeRole] : activeMembership?.role}
                      </p>
                    </div>
                    {activeRole && (
                      <Link
                        href={getDefaultRouteForRole(activeRole)}
                        role="menuitem"
                        className="mt-1 flex items-center gap-2 rounded-lg px-2.5 py-2 text-xs font-medium text-ink hover:bg-ivory"
                      >
                        <IconLayoutDashboard className="h-3.5 w-3.5 text-forest" />
                        Go to my workspace
                      </Link>
                    )}
                    <button
                      type="button"
                      role="menuitem"
                      onClick={handleLogout}
                      className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-xs font-medium text-red-700 hover:bg-red-50 cursor-pointer"
                    >
                      <IconLogOut className="h-3.5 w-3.5" />
                      Sign out
                    </button>
                  </div>
                )}
              </div>
            </div>
          </div>
          {subtitle && (
            <div className="mx-auto max-w-7xl border-t border-border-warm/60 px-4 py-2 text-xs text-ink-muted sm:px-6">
              {subtitle}
            </div>
          )}
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6">
          {!isRouteAllowed ? (
            <Card className="mx-auto max-w-lg p-6">
              <div className="flex items-start gap-3">
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-amber-50 text-amber-800">
                  <IconShield className="h-5 w-5" />
                </div>
                <div>
                  <h2 className="text-base font-semibold text-ink">
                    Workspace access restricted
                  </h2>
                  <p className="mt-1 text-sm text-ink-muted">
                    Your verified hotel role (
                    <span className="font-medium text-ink">
                      {activeRole ? ROLE_LABELS[activeRole] : "Unassigned"}
                    </span>
                    ) does not permit access to this route. Permissions are
                    enforced by the StayOS backend.
                  </p>
                  <div className="mt-4 flex flex-wrap gap-2">
                    {activeRole && (
                      <Link
                        href={getDefaultRouteForRole(activeRole)}
                        className="inline-flex h-9 items-center rounded-lg bg-forest px-4 text-sm font-medium text-white hover:bg-forest-hover"
                      >
                        Return to my workspace
                      </Link>
                    )}
                    <Button variant="secondary" size="sm" onClick={handleLogout}>
                      Switch account
                    </Button>
                  </div>
                </div>
              </div>
            </Card>
          ) : (
            children
          )}
        </main>
      </div>
    </div>
  );
}
