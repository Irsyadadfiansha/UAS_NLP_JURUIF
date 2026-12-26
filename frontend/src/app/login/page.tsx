"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowLeft, BookOpen } from "lucide-react";
import { AlertBanner } from "@/components/ui/AlertBanner";
import { Button } from "@/components/ui/Button";
import { Input } from "@/components/ui/FormFields";
import { ThemeToggle } from "@/components/ui/ThemeToggle";
import { ApiClientError } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";

export default function LoginPage() {
  const router = useRouter();
  const { login } = useAuth();

  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!identifier.trim() || !password) {
      setError("NIM atau email serta kata sandi wajib diisi.");
      return;
    }
    setSubmitting(true);
    try {
      const loggedUser = await login(identifier.trim(), password);
      if (loggedUser.role === "admin") {
        router.push("/admin");
      } else {
        router.push("/");
      }
    } catch (err) {
      if (err instanceof ApiClientError) {
        setError(err.message);
      } else {
        setError("Gagal masuk. Periksa koneksi ke server.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen flex flex-col bg-[var(--bg-main)] text-[var(--text-primary)]">
      <header className="h-14 flex items-center justify-between px-4 border-b border-[var(--border-default)] bg-[var(--bg-surface)]">
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-[var(--text-primary)] hover:underline"
        >
          <ArrowLeft className="w-4 h-4" aria-hidden="true" />
          Kembali ke Chat
        </Link>
        <ThemeToggle />
      </header>

      <main className="flex-1 flex items-center justify-center p-4">
        <div className="w-full max-w-md rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-6 space-y-5">
          <div className="space-y-1.5">
            <div className="flex items-center gap-2">
              <span className="inline-flex items-center justify-center w-8 h-8 rounded-lg bg-[var(--accent-primary)] text-[var(--text-on-accent)]">
                <BookOpen className="w-4 h-4" aria-hidden="true" />
              </span>
              <h1 className="text-xl font-semibold tracking-tight text-[var(--text-primary)]">
                Masuk ke JuruIF
              </h1>
            </div>
            <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
              Gunakan NIM atau email dan kata sandi akun yang telah didaftarkan oleh administrator.
            </p>
          </div>

          {error && <AlertBanner variant="danger">{error}</AlertBanner>}

          <form onSubmit={handleSubmit} className="space-y-4">
            <Input
              label="NIM atau Email"
              type="text"
              autoComplete="username"
              placeholder="Contoh: 12345678 atau nama@email.ac.id"
              value={identifier}
              onChange={(e) => setIdentifier(e.target.value)}
              required
            />
            <Input
              label="Kata Sandi"
              type="password"
              autoComplete="current-password"
              placeholder="Masukkan kata sandi"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              required
            />
            <Button type="submit" variant="primary" isLoading={submitting} className="w-full">
              Masuk
            </Button>
          </form>

          <p className="text-xs text-[var(--text-secondary)] text-center pt-2 border-t border-[var(--border-default)]">
            Belum memiliki akun? Anda tetap dapat bertanya lewat{" "}
            <Link
              href="/"
              className="font-medium underline text-[var(--accent-text-accessible)] decoration-[var(--accent-alt)]"
            >
              Mode Tamu
            </Link>
            .
          </p>
        </div>
      </main>
    </div>
  );
}
