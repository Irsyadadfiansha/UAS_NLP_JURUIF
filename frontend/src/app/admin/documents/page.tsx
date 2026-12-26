"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Eye, FolderSync, Power, RefreshCw, Trash2, Upload } from "lucide-react";
import { AlertBanner } from "@/components/ui/AlertBanner";
import { Badge, type BadgeVariant } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { EmptyState, Skeleton } from "@/components/ui/Feedback";
import { Input } from "@/components/ui/FormFields";
import { ConfirmDialog, Modal } from "@/components/ui/Modal";
import { Pagination } from "@/components/ui/Pagination";
import { ApiClientError, apiRequest } from "@/lib/api";
import type { ChunkItem, DocumentItem, PaginatedResponse } from "@/lib/types";

function statusVariant(status: string): BadgeVariant {
  if (status === "completed") return "success";
  if (status === "failed") return "danger";
  return "warning";
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export default function AdminDocumentsPage() {
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const pageSize = 10;
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Upload form
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [uploading, setUploading] = useState(false);
  const [syncing, setSyncing] = useState(false);

  // Chunks modal
  const [chunkDoc, setChunkDoc] = useState<DocumentItem | null>(null);
  const [chunks, setChunks] = useState<ChunkItem[]>([]);
  const [chunksTotal, setChunksTotal] = useState(0);
  const [chunksPage, setChunksPage] = useState(1);
  const [chunkSearch, setChunkSearch] = useState("");
  const [chunksLoading, setChunksLoading] = useState(false);

  // Delete confirm
  const [deletingDoc, setDeletingDoc] = useState<DocumentItem | null>(null);
  const [deleting, setDeleting] = useState(false);

  const loadDocs = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = new URLSearchParams({
        page: String(page),
        page_size: String(pageSize),
      });
      if (search.trim()) params.set("search", search.trim());
      const res = await apiRequest<PaginatedResponse<DocumentItem>>(
        `/api/v1/admin/documents?${params.toString()}`
      );
      setDocs(res.items);
      setTotal(res.total);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Gagal memuat daftar dokumen.");
    } finally {
      setLoading(false);
    }
  }, [page, search]);

  useEffect(() => {
    loadDocs();
  }, [loadDocs]);

  // Poll while any doc or latest job is queued/running
  useEffect(() => {
    const hasInFlight = docs.some(
      (d) =>
        d.status === "queued" ||
        d.status === "running" ||
        d.latest_job?.status === "queued" ||
        d.latest_job?.status === "running"
    );
    if (!hasInFlight) return;
    const timer = setInterval(loadDocs, 4000);
    return () => clearInterval(timer);
  }, [docs, loadDocs]);

  const loadChunks = useCallback(async () => {
    if (!chunkDoc) return;
    setChunksLoading(true);
    try {
      const params = new URLSearchParams({
        page: String(chunksPage),
        page_size: "10",
      });
      if (chunkSearch.trim()) params.set("search", chunkSearch.trim());
      const res = await apiRequest<PaginatedResponse<ChunkItem>>(
        `/api/v1/admin/documents/${chunkDoc.id}/chunks?${params.toString()}`
      );
      setChunks(res.items);
      setChunksTotal(res.total);
    } finally {
      setChunksLoading(false);
    }
  }, [chunkDoc, chunksPage, chunkSearch]);

  useEffect(() => {
    if (chunkDoc) loadChunks();
  }, [chunkDoc, loadChunks]);

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) {
      setError("Pilih file PDF terlebih dahulu.");
      return;
    }
    setUploading(true);
    setError(null);
    setNotice(null);
    try {
      const formData = new FormData();
      formData.append("file", file);
      if (title.trim()) formData.append("title", title.trim());
      await apiRequest<DocumentItem>("/api/v1/admin/documents/upload", {
        method: "POST",
        body: formData,
      });
      setFile(null);
      setTitle("");
      setNotice("Dokumen berhasil diunggah dan masuk antrean ingestion.");
      await loadDocs();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Gagal mengunggah dokumen.");
    } finally {
      setUploading(false);
    }
  };

  const handleSyncFolder = async () => {
    setSyncing(true);
    setError(null);
    setNotice(null);
    try {
      const res = await apiRequest<{ queued_count: number }>("/api/v1/admin/documents/sync-folder", {
        method: "POST",
      });
      setNotice(
        res.queued_count > 0
          ? `${res.queued_count} dokumen PDF baru dari folder data/documents/ dimasukkan ke antrean.`
          : "Tidak ada PDF baru di folder data/documents/."
      );
      await loadDocs();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Gagal memindai folder dokumen.");
    } finally {
      setSyncing(false);
    }
  };

  const handleToggleActive = async (doc: DocumentItem) => {
    setError(null);
    try {
      await apiRequest(`/api/v1/admin/documents/${doc.id}`, {
        method: "PATCH",
        body: JSON.stringify({ is_active: !doc.is_active }),
      });
      await loadDocs();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Gagal mengubah status dokumen.");
    }
  };

  const handleReindex = async (doc: DocumentItem) => {
    setError(null);
    setNotice(null);
    try {
      await apiRequest(`/api/v1/admin/documents/${doc.id}/reindex`, { method: "POST" });
      setNotice(`Re-index atomik untuk "${doc.title}" masuk antrean. Chunk lama tetap aktif hingga selesai.`);
      await loadDocs();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Gagal menjadwalkan re-index.");
    }
  };

  const handleConfirmDelete = async () => {
    if (!deletingDoc) return;
    setDeleting(true);
    try {
      await apiRequest(`/api/v1/admin/documents/${deletingDoc.id}`, { method: "DELETE" });
      setDeletingDoc(null);
      setNotice("Dokumen dihapus. Snapshot sitasi pada riwayat percakapan lama tetap terjaga.");
      await loadDocs();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Gagal menghapus dokumen.");
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl md:text-2xl font-semibold tracking-tight text-[var(--text-primary)]">
            Manajemen Dokumen Akademik
          </h1>
          <p className="text-xs text-[var(--text-secondary)] mt-0.5">
            Unggah dokumen PDF resmi, pantau status ekstraksi/OCR, periksa chunk, dan kelola
            re-index secara atomik.
          </p>
        </div>
        <Button variant="secondary" size="sm" onClick={handleSyncFolder} isLoading={syncing}>
          <FolderSync className="w-4 h-4" aria-hidden="true" />
          Sinkronkan data/documents/
        </Button>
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

      {/* Upload Form */}
      <form
        onSubmit={handleUpload}
        className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-4 space-y-3"
      >
        <h2 className="text-sm font-semibold text-[var(--text-primary)]">Unggah Dokumen PDF</h2>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 items-end">
          <div className="flex flex-col gap-1.5">
            <label htmlFor="pdf-file-input" className="text-sm font-medium text-[var(--text-primary)]">
              File PDF
            </label>
            <input
              id="pdf-file-input"
              type="file"
              accept=".pdf,application/pdf"
              onChange={(e) => setFile(e.target.files?.[0] || null)}
              className="h-10 w-full rounded-lg border border-[var(--border-input)] bg-[var(--bg-main)] px-2.5 py-2 text-xs text-[var(--text-primary)] file:mr-3 file:rounded file:border-0 file:bg-[var(--bg-user-bubble)] file:px-2 file:py-1 file:text-xs file:font-medium file:text-[var(--text-primary)]"
            />
          </div>
          <Input
            label="Judul Dokumen (opsional)"
            placeholder="Otomatis dari nama file jika kosong"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
          <Button type="submit" variant="primary" isLoading={uploading} disabled={!file}>
            <Upload className="w-4 h-4" aria-hidden="true" />
            Unggah & Proses
          </Button>
        </div>
      </form>

      {/* Documents List */}
      <section className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-4 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="w-full sm:w-72">
            <Input
              type="search"
              placeholder="Cari judul atau nama file..."
              aria-label="Cari dokumen"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
          </div>
          <Button variant="secondary" size="sm" onClick={loadDocs} isLoading={loading}>
            <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
            Refresh
          </Button>
        </div>

        {loading && docs.length === 0 ? (
          <div className="space-y-2">
            <Skeleton className="h-12 w-full" />
            <Skeleton className="h-12 w-full" />
          </div>
        ) : docs.length === 0 ? (
          <EmptyState
            title="Belum ada dokumen"
            description="Unggah file PDF atau letakkan dokumen pada folder data/documents/ lalu klik Sinkronkan."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-sm">
              <thead>
                <tr className="border-b border-[var(--border-default)] text-xs text-[var(--text-secondary)]">
                  <th className="py-2.5 pr-3 font-medium">Dokumen</th>
                  <th className="py-2.5 px-3 font-medium">Status</th>
                  <th className="py-2.5 px-3 font-medium">Halaman / Chunk</th>
                  <th className="py-2.5 px-3 font-medium">Aktif</th>
                  <th className="py-2.5 pl-3 font-medium text-right">Aksi</th>
                </tr>
              </thead>
              <tbody>
                {docs.map((doc) => (
                  <tr
                    key={doc.id}
                    className="border-b last:border-b-0 border-[var(--border-default)] align-top"
                  >
                    <td className="py-3 pr-3 min-w-[200px]">
                      <p className="font-medium text-[var(--text-primary)]">{doc.title}</p>
                      <p className="text-xs text-[var(--text-secondary)] font-mono mt-0.5">
                        {doc.original_filename} · {formatBytes(doc.file_size_bytes)} · v{doc.active_version}
                      </p>
                      {(doc.error_message || doc.latest_job?.error_message) && (
                        <p className="text-xs text-[var(--semantic-danger)] mt-1">
                          {doc.latest_job?.error_message || doc.error_message}
                        </p>
                      )}
                    </td>
                    <td className="py-3 px-3">
                      <div className="flex flex-col gap-1 items-start">
                        <Badge variant={statusVariant(doc.status)}>{doc.status}</Badge>
                        {doc.latest_job && doc.latest_job.status !== doc.status && (
                          <Badge variant={statusVariant(doc.latest_job.status)}>
                            {doc.latest_job.job_type}: {doc.latest_job.status}
                          </Badge>
                        )}
                      </div>
                    </td>
                    <td className="py-3 px-3 font-mono text-xs text-[var(--text-primary)] whitespace-nowrap">
                      {doc.page_count} hal · {doc.active_chunk_count} chunk
                    </td>
                    <td className="py-3 px-3">
                      <Badge variant={doc.is_active ? "success" : "neutral"}>
                        {doc.is_active ? "Aktif" : "Nonaktif"}
                      </Badge>
                    </td>
                    <td className="py-3 pl-3">
                      <div className="flex flex-wrap items-center justify-end gap-1.5">
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => {
                            setChunkDoc(doc);
                            setChunksPage(1);
                            setChunkSearch("");
                          }}
                          disabled={doc.active_chunk_count === 0}
                          title="Lihat chunk dokumen"
                        >
                          <Eye className="w-3.5 h-3.5" aria-hidden="true" />
                          Chunk
                        </Button>
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => handleToggleActive(doc)}
                          title={doc.is_active ? "Nonaktifkan dari retrieval" : "Aktifkan untuk retrieval"}
                        >
                          <Power className="w-3.5 h-3.5" aria-hidden="true" />
                          {doc.is_active ? "Nonaktifkan" : "Aktifkan"}
                        </Button>
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => handleReindex(doc)}
                          title="Re-index atomik"
                        >
                          <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
                          Re-index
                        </Button>
                        <Button
                          variant="danger"
                          size="sm"
                          onClick={() => setDeletingDoc(doc)}
                          title="Hapus dokumen"
                        >
                          <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                          Hapus
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <Pagination total={total} page={page} pageSize={pageSize} onPageChange={setPage} />
      </section>

      {/* Chunks Viewer Modal */}
      <Modal
        open={Boolean(chunkDoc)}
        onClose={() => setChunkDoc(null)}
        title={`Daftar Chunk — ${chunkDoc?.title || ""}`}
        description={`Versi aktif v${chunkDoc?.active_version || 0} (${chunksTotal} chunk)`}
        maxWidthClass="max-w-3xl"
      >
        <div className="space-y-4">
          <Input
            type="search"
            placeholder="Cari isi chunk atau nama bagian/pasal..."
            value={chunkSearch}
            onChange={(e) => {
              setChunkSearch(e.target.value);
              setChunksPage(1);
            }}
          />

          {chunksLoading ? (
            <div className="space-y-2">
              <Skeleton className="h-24 w-full" />
              <Skeleton className="h-24 w-full" />
            </div>
          ) : chunks.length === 0 ? (
            <EmptyState title="Tidak ada chunk ditemukan" />
          ) : (
            <div className="space-y-3">
              {chunks.map((c) => (
                <div
                  key={c.id}
                  className="rounded-lg border border-[var(--border-default)] bg-[var(--bg-main)] p-3 space-y-2"
                >
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge variant="neutral">
                      <span className="font-mono">{c.chunk_code}</span>
                    </Badge>
                    <Badge variant="neutral">
                      Hal. {c.page_start === c.page_end ? c.page_start : `${c.page_start}–${c.page_end}`}
                    </Badge>
                    <Badge variant="neutral">
                      <span className="font-mono">{c.token_count} tok</span>
                    </Badge>
                    {c.is_table && <Badge variant="info">Tabel</Badge>}
                    {c.is_ocr && <Badge variant="warning">OCR</Badge>}
                    {c.section_title && (
                      <span className="text-xs font-medium text-[var(--text-secondary)]">
                        {c.section_title}
                      </span>
                    )}
                  </div>
                  <p className="text-xs leading-relaxed whitespace-pre-wrap text-[var(--text-primary)]">
                    {c.content}
                  </p>
                </div>
              ))}
            </div>
          )}

          <Pagination
            total={chunksTotal}
            page={chunksPage}
            pageSize={10}
            onPageChange={setChunksPage}
          />
        </div>
      </Modal>

      {/* Delete Confirmation */}
      <ConfirmDialog
        open={Boolean(deletingDoc)}
        onClose={() => setDeletingDoc(null)}
        onConfirm={handleConfirmDelete}
        isLoading={deleting}
        title="Hapus Dokumen"
        message={`Hapus dokumen "${deletingDoc?.title || ""}" beserta seluruh chunk-nya? Sitasi pada riwayat percakapan mahasiswa sebelumnya tetap terbaca melalui snapshot.`}
        confirmLabel="Ya, Hapus Dokumen"
      />
    </div>
  );
}
