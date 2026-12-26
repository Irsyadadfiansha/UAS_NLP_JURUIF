"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { RefreshCw } from "lucide-react";
import { AlertBanner } from "@/components/ui/AlertBanner";
import { Badge, type BadgeVariant } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { EmptyState, Skeleton } from "@/components/ui/Feedback";
import { ApiClientError, apiRequest } from "@/lib/api";
import type { AdminDashboardMetrics } from "@/lib/types";

function jobStatusVariant(status: string): BadgeVariant {
  if (status === "completed") return "success";
  if (status === "failed") return "danger";
  return "warning";
}

export default function AdminDashboardPage() {
  const [metrics, setMetrics] = useState<AdminDashboardMetrics | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await apiRequest<AdminDashboardMetrics>("/api/v1/admin/dashboard");
      setMetrics(data);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Gagal memuat data dashboard.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const statItems = metrics
    ? [
        {
          label: "Dokumen Aktif / Total",
          value: `${metrics.active_documents} / ${metrics.total_documents}`,
          hint: "Dokumen PDF terindeks",
        },
        {
          label: "Chunk Aktif",
          value: String(metrics.total_chunks),
          hint: "Potongan vektor aktif",
        },
        {
          label: "Percakapan Tersimpan",
          value: String(metrics.total_conversations),
          hint: "Riwayat mahasiswa",
        },
        {
          label: "Total Pertanyaan",
          value: String(metrics.total_questions),
          hint: "Tamu & mahasiswa",
        },
        {
          label: "Rasio Out-of-Scope",
          value:
            metrics.out_of_scope_ratio !== null
              ? `${(metrics.out_of_scope_ratio * 100).toFixed(1)}%`
              : "—",
          hint: "Pertanyaan di luar cakupan",
        },
        {
          label: "Rata-rata Latensi",
          value:
            metrics.avg_latency_ms !== null ? `${Math.round(metrics.avg_latency_ms)} ms` : "—",
          hint: "Waktu proses RAG",
        },
      ]
    : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl md:text-2xl font-semibold tracking-tight text-[var(--text-primary)]">
            Dashboard Operasional
          </h1>
          <p className="text-xs text-[var(--text-secondary)] mt-0.5">
            Ringkasan kondisi basis pengetahuan dan penggunaan nyata sistem JuruIF.
          </p>
        </div>
        <Button variant="secondary" size="sm" onClick={load} isLoading={loading}>
          <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
          Muat Ulang
        </Button>
      </div>

      {error && <AlertBanner variant="danger">{error}</AlertBanner>}

      {loading && !metrics ? (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-24 w-full" />
          ))}
        </div>
      ) : (
        <section
          aria-label="Metrik sistem"
          className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4"
        >
          {statItems.map((item) => (
            <div
              key={item.label}
              className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-4 space-y-1"
            >
              <p className="text-xs font-medium text-[var(--text-secondary)]">{item.label}</p>
              <p className="text-2xl font-semibold font-mono tracking-tight text-[var(--text-primary)]">
                {item.value}
              </p>
              <p className="text-xs text-[var(--text-secondary)]">{item.hint}</p>
            </div>
          ))}
        </section>
      )}

      {/* Latest ingestion job */}
      <section className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-4 md:p-5 space-y-3">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-base font-semibold text-[var(--text-primary)]">
            Status Ingestion Job Terakhir
          </h2>
          <Link
            href="/admin/documents"
            className="text-xs font-medium underline text-[var(--accent-text-accessible)] decoration-[var(--accent-alt)]"
          >
            Kelola Dokumen
          </Link>
        </div>

        {loading && !metrics ? (
          <Skeleton className="h-16 w-full" />
        ) : !metrics?.latest_ingestion_job ? (
          <EmptyState
            title="Belum ada ingestion job"
            description="Unggah dokumen PDF atau sinkronkan folder data/documents untuk memulai proses pengindeksan."
          />
        ) : (
          <div className="space-y-2 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-semibold text-[var(--text-primary)]">
                {metrics.latest_ingestion_job.document_title || metrics.latest_ingestion_job.document_id}
              </span>
              <Badge variant={jobStatusVariant(metrics.latest_ingestion_job.status)}>
                {metrics.latest_ingestion_job.status}
              </Badge>
              <Badge variant="neutral">{metrics.latest_ingestion_job.job_type}</Badge>
              <Badge variant="neutral">
                <span className="font-mono">v{metrics.latest_ingestion_job.target_version}</span>
              </Badge>
            </div>
            <div className="flex flex-wrap gap-4 text-xs text-[var(--text-secondary)] font-mono">
              <span>Halaman: {metrics.latest_ingestion_job.processed_pages}/{metrics.latest_ingestion_job.total_pages}</span>
              <span>Chunk: {metrics.latest_ingestion_job.total_chunks}</span>
              <span>OCR: {metrics.latest_ingestion_job.ocr_pages} hal</span>
            </div>
            {metrics.latest_ingestion_job.error_message && (
              <AlertBanner variant="danger">
                {metrics.latest_ingestion_job.error_message}
              </AlertBanner>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
