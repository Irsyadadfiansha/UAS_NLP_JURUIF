"use client";

import React, { useEffect, useState } from "react";
import { Plus, Trash2, UserPlus } from "lucide-react";
import { AlertBanner } from "@/components/ui/AlertBanner";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { EmptyState } from "@/components/ui/Feedback";
import { Input, Select, Textarea } from "@/components/ui/FormFields";
import { ConfirmDialog } from "@/components/ui/Modal";
import { ApiClientError, apiRequest } from "@/lib/api";
import type { PaginatedResponse, StarterPrompt, UserPublic } from "@/lib/types";

export default function AdminSettingsPage() {
  const [prompts, setPrompts] = useState<StarterPrompt[]>([]);
  const [users, setUsers] = useState<UserPublic[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // New starter prompt
  const [pLabel, setPLabel] = useState("");
  const [pText, setPText] = useState("");
  const [savingPrompt, setSavingPrompt] = useState(false);
  const [deletingPrompt, setDeletingPrompt] = useState<StarterPrompt | null>(null);

  // New user
  const [uName, setUName] = useState("");
  const [uEmail, setUEmail] = useState("");
  const [uNim, setUNim] = useState("");
  const [uPass, setUPass] = useState("");
  const [uRole, setURole] = useState<"student" | "admin">("student");
  const [savingUser, setSavingUser] = useState(false);

  const loadAll = async () => {
    try {
      const [pRes, uRes] = await Promise.all([
        apiRequest<StarterPrompt[]>("/api/v1/admin/starter-prompts"),
        apiRequest<PaginatedResponse<UserPublic>>("/api/v1/admin/users?page=1&page_size=50"),
      ]);
      setPrompts(pRes);
      setUsers(uRes.items);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Gagal memuat pengaturan.");
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const handleAddPrompt = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingPrompt(true);
    setError(null);
    setNotice(null);
    try {
      await apiRequest("/api/v1/admin/starter-prompts", {
        method: "POST",
        body: JSON.stringify({
          label: pLabel.trim(),
          prompt_text: pText.trim(),
          is_active: true,
          sort_order: prompts.length,
        }),
      });
      setPLabel("");
      setPText("");
      setNotice("Contoh pertanyaan ditambahkan.");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Gagal menambah contoh pertanyaan.");
    } finally {
      setSavingPrompt(false);
    }
  };

  const handleTogglePrompt = async (p: StarterPrompt) => {
    await apiRequest(`/api/v1/admin/starter-prompts/${p.id}`, {
      method: "PATCH",
      body: JSON.stringify({ is_active: !p.is_active }),
    });
    await loadAll();
  };

  const handleDeletePrompt = async () => {
    if (!deletingPrompt) return;
    await apiRequest(`/api/v1/admin/starter-prompts/${deletingPrompt.id}`, { method: "DELETE" });
    setDeletingPrompt(null);
    await loadAll();
  };

  const handleAddUser = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingUser(true);
    setError(null);
    setNotice(null);
    try {
      await apiRequest("/api/v1/admin/users", {
        method: "POST",
        body: JSON.stringify({
          full_name: uName.trim(),
          email: uEmail.trim(),
          nim: uNim.trim() || null,
          password: uPass,
          role: uRole,
        }),
      });
      setUName("");
      setUEmail("");
      setUNim("");
      setUPass("");
      setURole("student");
      setNotice("Akun pengguna baru berhasil dibuat.");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Gagal membuat akun pengguna.");
    } finally {
      setSavingUser(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl md:text-2xl font-semibold tracking-tight text-[var(--text-primary)]">
          Contoh Pertanyaan & Manajemen Akun
        </h1>
        <p className="text-xs text-[var(--text-secondary)] mt-0.5">
          Kelola contoh pertanyaan (prompt starter) yang tampil di halaman chat serta akun
          mahasiswa dan administrator.
        </p>
      </div>

      {error && (
        <AlertBanner variant="danger" onDismiss={() => setError(null)}>
          {error}
        </AlertBanner>
      )}
      {notice && (
        <AlertBanner variant="success" onDismiss={() => setNotice(null)}>
          {notice}
        </AlertBanner>
      )}

      {/* Starter Prompts */}
      <section className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-4 space-y-4">
        <div>
          <h2 className="text-base font-semibold text-[var(--text-primary)]">
            Contoh Pertanyaan (Prompt Starter)
          </h2>
          <p className="text-xs text-[var(--text-secondary)]">
            Jika daftar ini kosong atau tidak ada yang aktif, antarmuka chat tidak menampilkan chip
            contoh pertanyaan.
          </p>
        </div>

        <form onSubmit={handleAddPrompt} className="grid grid-cols-1 md:grid-cols-3 gap-3 items-end">
          <Input
            label="Label Singkat"
            placeholder="Contoh: Syarat Kerja Praktik"
            value={pLabel}
            onChange={(e) => setPLabel(e.target.value)}
            required
          />
          <Textarea
            label="Teks Pertanyaan"
            rows={1}
            placeholder="Tulis pertanyaan lengkap sesuai dokumen resmi..."
            value={pText}
            onChange={(e) => setPText(e.target.value)}
            required
          />
          <Button type="submit" variant="primary" isLoading={savingPrompt}>
            <Plus className="w-4 h-4" aria-hidden="true" />
            Tambah Prompt
          </Button>
        </form>

        {prompts.length === 0 ? (
          <EmptyState
            title="Belum ada contoh pertanyaan"
            description="Tambahkan contoh pertanyaan yang benar-benar sesuai dengan dokumen yang telah diunggah."
          />
        ) : (
          <div className="space-y-2">
            {prompts.map((p) => (
              <div
                key={p.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-[var(--border-default)] bg-[var(--bg-main)] p-3"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <p className="text-sm font-medium text-[var(--text-primary)]">{p.label}</p>
                    <Badge variant={p.is_active ? "success" : "neutral"}>
                      {p.is_active ? "Aktif" : "Nonaktif"}
                    </Badge>
                  </div>
                  <p className="text-xs text-[var(--text-secondary)] mt-0.5">{p.prompt_text}</p>
                </div>
                <div className="flex items-center gap-1.5">
                  <Button variant="secondary" size="sm" onClick={() => handleTogglePrompt(p)}>
                    {p.is_active ? "Nonaktifkan" : "Aktifkan"}
                  </Button>
                  <Button variant="danger" size="sm" onClick={() => setDeletingPrompt(p)}>
                    <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                  </Button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Users Management */}
      <section className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-4 space-y-4">
        <h2 className="text-base font-semibold text-[var(--text-primary)]">
          Akun Mahasiswa & Administrator
        </h2>

        <form onSubmit={handleAddUser} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          <Input
            label="Nama Lengkap"
            value={uName}
            onChange={(e) => setUName(e.target.value)}
            required
          />
          <Input
            label="Email"
            type="email"
            value={uEmail}
            onChange={(e) => setUEmail(e.target.value)}
            required
          />
          <Input
            label="NIM (opsional)"
            value={uNim}
            onChange={(e) => setUNim(e.target.value)}
          />
          <Input
            label="Kata Sandi (min. 8 karakter)"
            type="password"
            minLength={8}
            value={uPass}
            onChange={(e) => setUPass(e.target.value)}
            required
          />
          <Select
            label="Peran"
            value={uRole}
            onChange={(e) => setURole(e.target.value as "student" | "admin")}
          >
            <option value="student">Mahasiswa (student)</option>
            <option value="admin">Administrator (admin)</option>
          </Select>
          <div className="flex items-end pb-5">
            <Button type="submit" variant="primary" isLoading={savingUser} className="w-full">
              <UserPlus className="w-4 h-4" aria-hidden="true" />
              Buat Akun
            </Button>
          </div>
        </form>

        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse text-sm">
            <thead>
              <tr className="border-b border-[var(--border-default)] text-xs text-[var(--text-secondary)]">
                <th className="py-2 pr-3 font-medium">Nama</th>
                <th className="py-2 px-3 font-medium">Email</th>
                <th className="py-2 px-3 font-medium">NIM</th>
                <th className="py-2 pl-3 font-medium">Peran</th>
              </tr>
            </thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.id} className="border-b last:border-b-0 border-[var(--border-default)]">
                  <td className="py-2.5 pr-3 font-medium text-[var(--text-primary)]">
                    {u.full_name}
                  </td>
                  <td className="py-2.5 px-3 text-xs text-[var(--text-secondary)]">{u.email}</td>
                  <td className="py-2.5 px-3 font-mono text-xs text-[var(--text-primary)]">
                    {u.nim || "—"}
                  </td>
                  <td className="py-2.5 pl-3">
                    <Badge variant={u.role === "admin" ? "accent" : "neutral"}>{u.role}</Badge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <ConfirmDialog
        open={Boolean(deletingPrompt)}
        onClose={() => setDeletingPrompt(null)}
        onConfirm={handleDeletePrompt}
        title="Hapus Contoh Pertanyaan"
        message={`Hapus contoh pertanyaan "${deletingPrompt?.label || ""}"?`}
        confirmLabel="Ya, Hapus"
      />
    </div>
  );
}
