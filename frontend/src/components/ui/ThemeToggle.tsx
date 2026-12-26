"use client";

import React from "react";
import { Moon, Sun } from "lucide-react";
import { useTheme } from "@/lib/theme-context";

export function ThemeToggle({ compact = false }: { compact?: boolean }) {
  const { theme, toggleTheme, mounted } = useTheme();

  if (!mounted) {
    return (
      <div
        className="h-8 w-8 md:w-28 rounded-lg bg-[var(--bg-user-bubble)] border border-[var(--border-default)]"
        aria-hidden="true"
      />
    );
  }

  const isDark = theme === "dark";
  const label = isDark ? "Mode Terang" : "Mode Gelap";
  const ariaLabel = isDark ? "Beralih ke Mode Terang" : "Beralih ke Mode Gelap";

  return (
    <button
      type="button"
      onClick={toggleTheme}
      aria-label={ariaLabel}
      title={ariaLabel}
      className="inline-flex items-center justify-center gap-1.5 h-8 px-2.5 rounded-lg border border-[var(--border-input)] bg-[var(--bg-surface)] text-[var(--text-primary)] hover:bg-[var(--bg-user-bubble)] text-xs font-medium transition-colors cursor-pointer"
    >
      {isDark ? (
        <Sun className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
      ) : (
        <Moon className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
      )}
      {!compact && <span className="hidden sm:inline">{label}</span>}
    </button>
  );
}
