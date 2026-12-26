"use client";

import React, { useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  ArrowLeft,
  BarChart3,
  BookOpen,
  FileText,
  FlaskConical,
  LayoutDashboard,
  LogOut,
  Menu,
  Sliders,
  X,
} from "lucide-react";
import { AlertBanner } from "@/components/ui/AlertBanner";
import { Button } from "@/components/ui/Button";
import { Skeleton } from "@/components/ui/Feedback";
import { ThemeToggle } from "@/components/ui/ThemeToggle";
import { useAuth } from "@/lib/auth-context";

const NAV_ITEMS = [
  { href: "/admin", label: "Dashboard", Icon: LayoutDashboard },
  { href: "/admin/documents", label: "Dokumen", Icon: FileText },
  { href: "/admin/testing", label: "Pengujian Chatbot", Icon: FlaskConical },
  { href: "/admin/evaluation", label: "Evaluasi Model", Icon: BarChart3 },
  { href: "/admin/settings", label: "Prompt & Akun", Icon: Sliders },
];

export function AdminShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, loading, logout } = useAuth();
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  if (loading) {
    return (
      <div className="min-h-screen bg-[var(--bg-main)] p-6 max-w-5xl mx-auto space-y-4">
        <Skeleton className="h-10 w-64" />
        <Skeleton className="h-40 w-full" />
      </div>
    );
  }

  if (!user) {
    return (
      <div className="min-h-screen flex items-center justify-center p-4 bg-[var(--bg-main)]">
        <div className="max-w-md w-full rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-6 space-y-4">
          <AlertBanner variant="warning" title="Autentikasi Diperlukan">
            Silakan masuk menggunakan akun administrator untuk membuka panel admin JuruIF.
          </AlertBanner>
          <div className="flex items-center justify-between gap-2">
            <Link href="/" className="text-xs font-medium text-[var(--text-secondary)] hover:underline">
              Kembali ke Chat
            </Link>
            <Link
              href="/login"
              className="inline-flex items-center h-9 px-4 rounded-lg bg-[var(--accent-primary)] text-[var(--text-on-accent)] text-sm font-semibold"
            >
              Masuk
            </Link>
          </div>
        </div>
      </div>
    );
  }

  if (user.role !== "admin") {
    return (
      <div className="min-h-screen flex items-center justify-center p-4 bg-[var(--bg-main)]">
        <div className="max-w-md w-full rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-6 space-y-4">
          <AlertBanner variant="danger" title="Akses Ditolak (403)">
            Halaman ini khusus untuk administrator. Akun Anda memiliki peran mahasiswa.
          </AlertBanner>
          <div className="flex justify-end">
            <Link
              href="/"
              className="inline-flex items-center h-9 px-4 rounded-lg bg-[var(--accent-primary)] text-[var(--text-on-accent)] text-sm font-semibold"
            >
              Kembali ke Chat
            </Link>
          </div>
        </div>
      </div>
    );
  }

  const handleLogout = async () => {
    await logout();
    router.push("/login");
  };

  const navContent = (
    <nav aria-label="Navigasi Admin" className="flex flex-col h-full bg-[var(--bg-surface)] p-3 space-y-1">
      <div className="flex items-center justify-between px-2 py-2 mb-2 border-b border-[var(--border-default)]">
        <div className="flex items-center gap-2">
          <span className="inline-flex items-center justify-center w-7 h-7 rounded-lg bg-[var(--accent-primary)] text-[var(--text-on-accent)]">
            <BookOpen className="w-4 h-4" aria-hidden="true" />
          </span>
          <div>
            <p className="text-sm font-semibold leading-tight text-[var(--text-primary)]">JuruIF</p>
            <p className="text-[11px] text-[var(--text-secondary)]">Panel Admin</p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => setMobileNavOpen(false)}
          aria-label="Tutup menu navigasi"
          className="md:hidden p-1 rounded-lg text-[var(--text-secondary)] hover:bg-[var(--bg-user-bubble)] cursor-pointer"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      {NAV_ITEMS.map(({ href, label, Icon }) => {
        const active =
          href === "/admin" ? pathname === "/admin" : pathname.startsWith(href);
        return (
          <Link
            key={href}
            href={href}
            onClick={() => setMobileNavOpen(false)}
            className={`flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm font-medium border transition-colors ${
              active
                ? "bg-[var(--accent-muted)] border-[var(--accent-primary)] text-[var(--text-primary)]"
                : "border-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-user-bubble)]"
            }`}
          >
            <Icon className="w-4 h-4 shrink-0" aria-hidden="true" />
            <span>{label}</span>
          </Link>
        );
      })}

      <div className="mt-auto pt-3 border-t border-[var(--border-default)] space-y-1">
        <Link
          href="/"
          className="flex items-center gap-2 px-3 py-2 rounded-lg text-xs font-medium text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-user-bubble)]"
        >
          <ArrowLeft className="w-3.5 h-3.5" aria-hidden="true" />
          Kembali ke Antarmuka Chat
        </Link>
      </div>
    </nav>
  );

  return (
    <div className="min-h-screen flex bg-[var(--bg-main)] text-[var(--text-primary)]">
      {/* Desktop Sidebar */}
      <aside className="hidden md:block w-60 shrink-0 border-r border-[var(--border-default)]">
        <div className="sticky top-0 h-screen">{navContent}</div>
      </aside>

      {/* Mobile Drawer */}
      {mobileNavOpen && (
        <div
          className="md:hidden fixed inset-0 z-40 flex bg-black/60"
          role="dialog"
          aria-modal="true"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) setMobileNavOpen(false);
          }}
        >
          <div className="w-64 max-w-[85vw] h-full shadow-lg border-r border-[var(--border-default)]">
            {navContent}
          </div>
        </div>
      )}

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-14 sticky top-0 z-20 flex items-center justify-between gap-2 px-4 border-b border-[var(--border-default)] bg-[var(--bg-surface)]">
          <div className="flex items-center gap-2 min-w-0">
            <button
              type="button"
              onClick={() => setMobileNavOpen(true)}
              aria-label="Buka navigasi admin"
              className="md:hidden p-1.5 rounded-lg text-[var(--text-primary)] hover:bg-[var(--bg-user-bubble)] cursor-pointer"
            >
              <Menu className="w-5 h-5" />
            </button>
            <span className="text-sm font-medium text-[var(--text-secondary)] truncate">
              {user.full_name} ({user.email})
            </span>
          </div>
          <div className="flex items-center gap-2">
            <ThemeToggle />
            <Button variant="secondary" size="sm" onClick={handleLogout}>
              <LogOut className="w-3.5 h-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">Keluar</span>
            </Button>
          </div>
        </header>

        <main className="flex-1 p-4 md:p-6 max-w-6xl w-full mx-auto">{children}</main>
      </div>
    </div>
  );
}
