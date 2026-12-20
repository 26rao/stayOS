"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";

import {
  ApiError,
  STAFF_SESSION_EXPIRED,
  clearStoredToken,
  fetchMe,
  getStoredActiveHotelId,
  getStoredToken,
  setStoredActiveHotelId,
  setStoredStaffSession,
  signInWithSupabasePassword,
  type MeResponse,
  type MembershipSummary,
} from "@/lib/api";

export type StaffRole =
  | "owner"
  | "manager"
  | "reception"
  | "kitchen"
  | "housekeeping"
  | "maintenance";

export interface NavItem {
  label: string;
  href: string;
  icon:
    | "dashboard"
    | "calendar"
    | "bed"
    | "tasks"
    | "kitchen"
    | "inventory"
    | "analytics"
    | "knowledge"
    | "alerts";
  roles: StaffRole[];
}

export interface NavGroup {
  title: string;
  items: NavItem[];
}

export const ROLE_LABELS: Record<StaffRole, string> = {
  owner: "Property Owner",
  manager: "Hotel Manager",
  reception: "Front Desk",
  kitchen: "Culinary",
  housekeeping: "Housekeeping",
  maintenance: "Maintenance",
};

const VALID_ROLES = new Set<string>([
  "owner",
  "manager",
  "reception",
  "kitchen",
  "housekeeping",
  "maintenance",
]);

export function normalizeRole(raw: string | null | undefined): StaffRole | null {
  if (!raw) return null;
  return VALID_ROLES.has(raw) ? (raw as StaffRole) : null;
}

export function getDefaultRouteForRole(role: StaffRole): string {
  switch (role) {
    case "owner":
      return "/owner/analytics";
    case "manager":
      return "/manager";
    case "reception":
      return "/staff/reservations";
    case "kitchen":
      return "/staff/kitchen";
    case "housekeeping":
    case "maintenance":
      return "/staff/tasks";
  }
}

interface RouteRule {
  prefix: string;
  roles: StaffRole[];
}

const ROUTE_RULES: RouteRule[] = [
  { prefix: "/owner/analytics", roles: ["owner"] },
  { prefix: "/owner/knowledge", roles: ["owner"] },
  { prefix: "/owner/inventory", roles: ["owner", "manager", "kitchen"] },
  { prefix: "/owner/automation", roles: ["owner", "manager", "reception"] },
  { prefix: "/owner/rooms", roles: ["owner", "manager", "reception", "housekeeping"] },
  { prefix: "/manager", roles: ["owner", "manager"] },
  { prefix: "/staff/reservations", roles: ["owner", "manager", "reception"] },
  { prefix: "/staff/billing", roles: ["owner", "manager", "reception"] },
  { prefix: "/staff/kitchen", roles: ["owner", "manager", "reception", "kitchen"] },
  {
    prefix: "/staff/tasks",
    roles: ["owner", "manager", "reception", "housekeeping", "maintenance"],
  },
];

export function canRoleAccessPath(role: StaffRole, pathname: string): boolean {
  const rule = ROUTE_RULES.find(
    (r) => pathname === r.prefix || pathname.startsWith(`${r.prefix}/`),
  );
  if (!rule) return false;
  return rule.roles.includes(role);
}

const NAV_CATALOG: NavGroup[] = [
  {
    title: "Insights & Strategy",
    items: [
      {
        label: "Overview & Analytics",
        href: "/owner/analytics",
        icon: "analytics",
        roles: ["owner"],
      },
      {
        label: "AI Knowledge",
        href: "/owner/knowledge",
        icon: "knowledge",
        roles: ["owner"],
      },
    ],
  },
  {
    title: "Operations",
    items: [
      {
        label: "Manager Hub",
        href: "/manager",
        icon: "dashboard",
        roles: ["manager"],
      },
      {
        label: "Reservations",
        href: "/staff/reservations",
        icon: "calendar",
        roles: ["owner", "manager", "reception"],
      },
      {
        label: "Rooms & Readiness",
        href: "/owner/rooms",
        icon: "bed",
        roles: ["owner", "manager", "reception", "housekeeping"],
      },
      {
        label: "Tasks & Requests",
        href: "/staff/tasks",
        icon: "tasks",
        roles: ["owner", "manager", "reception", "housekeeping", "maintenance"],
      },
      {
        label: "Kitchen Queue",
        href: "/staff/kitchen",
        icon: "kitchen",
        roles: ["owner", "manager", "reception", "kitchen"],
      },
    ],
  },
  {
    title: "Inventory & Alerts",
    items: [
      {
        label: "Inventory",
        href: "/owner/inventory",
        icon: "inventory",
        roles: ["owner", "manager", "kitchen"],
      },
      {
        label: "Automation & Alerts",
        href: "/owner/automation",
        icon: "alerts",
        roles: ["owner", "manager", "reception"],
      },
    ],
  },
];

export function getAuthorizedNavGroups(role: StaffRole): NavGroup[] {
  return NAV_CATALOG.map((group) => ({
    title: group.title,
    items: group.items.filter((item) => item.roles.includes(role)),
  })).filter((group) => group.items.length > 0);
}

export interface BreadcrumbItem {
  label: string;
  href?: string;
}

const PATH_LABELS: Array<{ prefix: string; label: string }> = [
  { prefix: "/owner/analytics", label: "Revenue & Analytics" },
  { prefix: "/owner/rooms", label: "Rooms & Readiness" },
  { prefix: "/owner/inventory", label: "Inventory" },
  { prefix: "/owner/knowledge", label: "AI Knowledge" },
  { prefix: "/owner/automation", label: "Automation & Alerts" },
  { prefix: "/manager", label: "Operations Hub" },
  { prefix: "/staff/reservations", label: "Reservations" },
  { prefix: "/staff/kitchen", label: "Kitchen Queue" },
  { prefix: "/staff/tasks", label: "Staff Tasks" },
  { prefix: "/staff/billing", label: "Guest Folio & Checkout" },
];

export function getBreadcrumbs(
  pathname: string,
  role: StaffRole | null,
): BreadcrumbItem[] {
  const homeHref = role ? getDefaultRouteForRole(role) : "/";
  const workspaceLabel = role ? ROLE_LABELS[role] : "Workspace";
  const matched = PATH_LABELS.find(
    (entry) => pathname === entry.prefix || pathname.startsWith(`${entry.prefix}/`),
  );
  if (!matched) {
    return [{ label: workspaceLabel, href: homeHref }];
  }
  if (matched.prefix === homeHref) {
    return [{ label: workspaceLabel }, { label: matched.label }];
  }
  return [
    { label: workspaceLabel, href: homeHref },
    { label: matched.label },
  ];
}

export type AuthStatus =
  | "loading"
  | "authenticated"
  | "unauthenticated"
  | "expired"
  | "error";

interface AuthContextValue {
  status: AuthStatus;
  user: MeResponse | null;
  memberships: MembershipSummary[];
  activeMembership: MembershipSummary | null;
  activeRole: StaffRole | null;
  error: string | null;
  setActiveHotelId: (hotelId: string) => void;
  refreshSession: () => Promise<MeResponse | null>;
  signIn: (email: string, password: string) => Promise<{
    me: MeResponse;
    role: StaffRole;
    landingPath: string;
  }>;
  signOut: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function resolveMembership(
  memberships: MembershipSummary[],
  preferredHotelId: string | null,
): MembershipSummary | null {
  if (memberships.length === 0) return null;
  if (preferredHotelId) {
    const match = memberships.find((m) => m.hotel_id === preferredHotelId);
    if (match) return match;
  }
  return memberships[0];
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<AuthStatus>("loading");
  const [user, setUser] = useState<MeResponse | null>(null);
  const [activeHotelId, setActiveHotelIdState] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const sessionGeneration = useRef(0);

  const markExpired = useCallback(() => {
    sessionGeneration.current++;
    clearStoredToken();
    setUser(null);
    setActiveHotelIdState(null);
    setError("Your session expired. Please sign in again.");
    setStatus("expired");
  }, []);

  const refreshSession = useCallback(async (): Promise<MeResponse | null> => {
    const generation = ++sessionGeneration.current;
    const token = getStoredToken();
    if (!token) {
      setUser(null);
      setError(null);
      setStatus("unauthenticated");
      return null;
    }

    setStatus("loading");
    setError(null);
    try {
      const me = await fetchMe();
      if (generation !== sessionGeneration.current) return null;
      setUser(me);
      const chosen = resolveMembership(me.memberships, getStoredActiveHotelId());
      if (chosen) {
        setActiveHotelIdState(chosen.hotel_id);
        setStoredActiveHotelId(chosen.hotel_id);
      } else {
        setActiveHotelIdState(null);
      }
      setStatus("authenticated");
      return me;
    } catch (err) {
      if (generation !== sessionGeneration.current) return null;
      if (err instanceof ApiError && err.status === 401) {
        markExpired();
        return null;
      }
      setError(
        err instanceof Error
          ? err.message
          : "Unable to verify your session right now.",
      );
      setStatus("error");
      return null;
    }
  }, [markExpired]);

  useEffect(() => {
    window.addEventListener(STAFF_SESSION_EXPIRED, markExpired);
    void refreshSession();
    return () => window.removeEventListener(STAFF_SESSION_EXPIRED, markExpired);
  }, [markExpired, refreshSession]);

  const setActiveHotelId = useCallback(
    (hotelId: string) => {
      if (!user?.memberships.some((m) => m.hotel_id === hotelId)) {
        return;
      }
      setActiveHotelIdState(hotelId);
      setStoredActiveHotelId(hotelId);
    },
    [user],
  );

  const signIn = useCallback(
    async (
      email: string,
      password: string,
    ): Promise<{ me: MeResponse; role: StaffRole; landingPath: string }> => {
      const generation = ++sessionGeneration.current;
      const session = await signInWithSupabasePassword(email, password);
      const me = await fetchMe(session.access_token);
      if (generation !== sessionGeneration.current) throw new Error("Sign-in was interrupted. Please try again.");
      if (me.memberships.length === 0) {
        clearStoredToken();
        setUser(null);
        setActiveHotelIdState(null);
        setStatus("unauthenticated");
        throw new Error(
          "No active hotel membership is assigned to this account. Ask your hotel owner to onboard your role.",
        );
      }
      const chosen = resolveMembership(me.memberships, getStoredActiveHotelId());
      if (!chosen) {
        clearStoredToken();
        throw new Error("Unable to resolve hotel workspace for this account.");
      }
      const role = normalizeRole(chosen.role);
      if (!role) {
        clearStoredToken();
        throw new Error(`Unsupported hotel role '${chosen.role}'.`);
      }
      setStoredStaffSession(session);
      setUser(me);
      setActiveHotelIdState(chosen.hotel_id);
      setStoredActiveHotelId(chosen.hotel_id);
      setError(null);
      setStatus("authenticated");
      return { me, role, landingPath: getDefaultRouteForRole(role) };
    },
    [],
  );

  const signOut = useCallback(() => {
    sessionGeneration.current++;
    clearStoredToken();
    setUser(null);
    setActiveHotelIdState(null);
    setError(null);
    setStatus("unauthenticated");
  }, []);

  const memberships = useMemo(() => user?.memberships ?? [], [user]);
  const activeMembership = useMemo(
    () => resolveMembership(memberships, activeHotelId),
    [memberships, activeHotelId],
  );
  const activeRole = normalizeRole(activeMembership?.role);

  const value = useMemo<AuthContextValue>(
    () => ({
      status,
      user,
      memberships,
      activeMembership,
      activeRole,
      error,
      setActiveHotelId,
      refreshSession,
      signIn,
      signOut,
    }),
    [
      status,
      user,
      memberships,
      activeMembership,
      activeRole,
      error,
      setActiveHotelId,
      refreshSession,
      signIn,
      signOut,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
