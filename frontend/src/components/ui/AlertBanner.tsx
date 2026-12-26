"use client";

import React from "react";
import { AlertCircle, AlertTriangle, CheckCircle2, Info, X } from "lucide-react";

export type AlertVariant = "info" | "warning" | "danger" | "success";

const ALERT_STYLES: Record<AlertVariant, { wrap: string; Icon: React.ComponentType<{ className?: string }> }> = {
  info: {
    wrap: "bg-[var(--semantic-info-bg)] text-[var(--semantic-info)] border-[var(--semantic-info)]/30",
    Icon: Info,
  },
  warning: {
    wrap: "bg-[var(--semantic-warning-bg)] text-[var(--semantic-warning)] border-[var(--semantic-warning)]/30",
    Icon: AlertTriangle,
  },
  danger: {
    wrap: "bg-[var(--semantic-danger-bg)] text-[var(--semantic-danger)] border-[var(--semantic-danger)]/30",
    Icon: AlertCircle,
  },
  success: {
    wrap: "bg-[var(--semantic-success-bg)] text-[var(--semantic-success)] border-[var(--semantic-success)]/30",
    Icon: CheckCircle2,
  },
};

export function AlertBanner({
  variant = "info",
  title,
  children,
  action,
  onDismiss,
  className = "",
}: {
  variant?: AlertVariant;
  title?: string;
  children: React.ReactNode;
  action?: React.ReactNode;
  onDismiss?: () => void;
  className?: string;
}) {
  const { wrap, Icon } = ALERT_STYLES[variant];
  return (
    <div
      role={variant === "danger" ? "alert" : "status"}
      className={`flex items-start gap-2.5 rounded-xl border px-3.5 py-2.5 text-sm ${wrap} ${className}`}
    >
      <Icon className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
      <div className="flex-1 min-w-0">
        {title && <p className="font-semibold text-xs mb-0.5">{title}</p>}
        <div className="text-xs md:text-sm leading-relaxed text-[var(--text-primary)]">{children}</div>
      </div>
      {action && <div className="shrink-0">{action}</div>}
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Tutup pemberitahuan"
          className="p-1 rounded-md hover:bg-black/10 cursor-pointer shrink-0"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      )}
    </div>
  );
}
