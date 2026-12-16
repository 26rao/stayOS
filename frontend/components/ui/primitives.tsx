import type { ButtonHTMLAttributes, HTMLAttributes, ReactNode } from "react";

import { IconAlertTriangle, IconRefresh } from "@/components/ui/icons";
import { cn } from "@/lib/cn";

type ButtonVariant = "primary" | "secondary" | "accent" | "ghost" | "danger";
type ButtonSize = "sm" | "md";

const BUTTON_VARIANTS: Record<ButtonVariant, string> = {
  primary:
    "bg-forest text-white hover:bg-forest-hover shadow-xs disabled:opacity-50",
  secondary:
    "border border-border-warm bg-surface text-ink hover:bg-ivory disabled:opacity-50",
  accent:
    "bg-gold text-ink hover:bg-[#C4AA76] shadow-xs disabled:opacity-50",
  ghost:
    "text-ink-muted hover:bg-ivory hover:text-ink disabled:opacity-50",
  danger:
    "bg-red-700 text-white hover:bg-red-800 disabled:opacity-50",
};

const BUTTON_SIZES: Record<ButtonSize, string> = {
  sm: "h-8 px-3 text-xs",
  md: "h-10 px-4 text-sm",
};

export function Button({
  variant = "primary",
  size = "md",
  className,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: ButtonVariant;
  size?: ButtonSize;
}) {
  return (
    <button
      className={cn(
        "inline-flex items-center justify-center gap-2 rounded-control font-medium motion-safe:transition-colors cursor-pointer disabled:cursor-not-allowed",
        BUTTON_VARIANTS[variant],
        BUTTON_SIZES[size],
        className,
      )}
      {...props}
    />
  );
}

type BadgeVariant = "neutral" | "forest" | "gold" | "success" | "warning" | "danger";

const BADGE_VARIANTS: Record<BadgeVariant, string> = {
  neutral: "bg-ivory text-ink-muted border-border-warm",
  forest: "bg-forest-soft text-forest border-forest/15",
  gold: "bg-gold-soft text-gold-ink border-gold/30",
  success: "bg-emerald-50 text-emerald-800 border-emerald-200",
  warning: "bg-amber-50 text-amber-800 border-amber-200",
  danger: "bg-red-50 text-red-700 border-red-200",
};

export function Badge({
  variant = "neutral",
  className,
  children,
}: {
  variant?: BadgeVariant;
  className?: string;
  children: ReactNode;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-medium",
        BADGE_VARIANTS[variant],
        className,
      )}
    >
      {children}
    </span>
  );
}

export function Card({
  className,
  ...props
}: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        "rounded-panel border border-border-warm bg-surface shadow-panel",
        className,
      )}
      {...props}
    />
  );
}

export function Skeleton({ className }: { className?: string }) {
  return (
    <div
      aria-hidden="true"
      className={cn("motion-safe:animate-pulse rounded-control bg-border-warm", className)}
    />
  );
}

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon?: ReactNode;
  title: string;
  description: string;
  action?: ReactNode;
}) {
  return (
    <Card className="flex flex-col items-center justify-center px-6 py-12 text-center">
      {icon && (
        <div className="mb-3 flex h-11 w-11 items-center justify-center rounded-full bg-ivory text-forest">
          {icon}
        </div>
      )}
      <h3 className="text-sm font-semibold text-ink">{title}</h3>
      <p className="mt-1 max-w-sm text-sm text-ink-muted">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </Card>
  );
}

export function ErrorBanner({
  message,
  onRetry,
  className,
}: {
  message: string;
  onRetry?: () => void;
  className?: string;
}) {
  return (
    <div
      role="alert"
      className={cn(
        "flex flex-wrap items-center justify-between gap-3 rounded-panel border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800",
        className,
      )}
    >
      <div className="flex items-center gap-2.5">
        <IconAlertTriangle className="h-4 w-4 shrink-0 text-red-700" />
        <span>{message}</span>
      </div>
      {onRetry && (
        <Button type="button" variant="secondary" size="sm" onClick={onRetry}>
          <IconRefresh className="h-3.5 w-3.5" />
          Retry
        </Button>
      )}
    </div>
  );
}
