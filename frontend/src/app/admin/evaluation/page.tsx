"use client";

import React, { useCallback, useEffect, useState } from "react";
import { CheckSquare, Play, Plus, RefreshCw, Trash2, Upload } from "lucide-react";
import { AlertBanner } from "@/components/ui/AlertBanner";
import { Badge, type BadgeVariant } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { EmptyState, Skeleton } from "@/components/ui/Feedback";
import { Input, Select, Textarea } from "@/components/ui/FormFields";
import { ConfirmDialog, Modal } from "@/components/ui/Modal";
import { Pagination } from "@/components/ui/Pagination";
import { ApiClientError, apiRequest } from "@/lib/api";
import type {
  EvalCase,
  EvalResultItem,
  EvalRun,
  PaginatedResponse,
} from "@/lib/types";

function fmtPct(v: number | null | undefined): string {
  if (v === null || v === undefined) return "—";
  return `${(v * 100).toFixed(1)}%`;
}

function fmtNum(v: number | null | undefined, digits = 3): string {
  if (v === null || v === undefined) return "—";
  return v.toFixed(digits);
}

function runStatusVariant(status: string): BadgeVariant {
  if (status === "completed") return "success";
  if (status === "failed") return "danger";
  return "warning";
}

export default function AdminEvaluationPage() {
  const [tab, setTab] = useState<"runs" | "cases">("runs");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // --- Eval Cases state ---
  const [cases, setCases] = useState<EvalCase[]>([]);
  const [casesTotal, setCasesTotal] = useState(0);
  const [casesPage, setCasesPage] = useState(1);
  const [casesLoading, setCasesLoading] = useState(false);

  const [caseModalOpen, setCaseModalOpen] = useState(false);
  const [editingCase, setEditingCase] = useState<EvalCase | null>(null);
  const [caseForm, setCaseForm] = useState({
    question: "",
    expected_answer: "",
    expected_document: "",
    expected_page: "",
    is_in_scope: "true",
    notes: "",
  });
  const [savingCase, setSavingCase] = useState(false);
  const [deletingCase, setDeletingCase] = useState<EvalCase | null>(null);
  const [csvFile, setCsvFile] = useState<File | null>(null);
  const [importingCsv, setImportingCsv] = useState(false);

  // --- Eval Runs state ---
  const [runs, setRuns] = useState<EvalRun[]>([]);
  const [runsTotal, setRunsTotal] = useState(0);
  const [runsPage, setRunsPage] = useState(1);
  const [runsLoading, setRunsLoading] = useState(false);

  const [runName, setRunName] = useState("");
  const [runTopK, setRunTopK] = useState("7");
  const [runThreshold, setRunThreshold] = useState("0.50");
  const [runUseLlmJudge, setRunUseLlmJudge] = useState(true);
  const [startingRun, setStartingRun] = useState(false);

  // --- Selected Run Results & Manual Review ---
  const [selectedRun, setSelectedRun] = useState<EvalRun | null>(null);
  const [results, setResults] = useState<EvalResultItem[]>([]);
  const [resultsTotal, setResultsTotal] = useState(0);
  const [resultsPage, setResultsPage] = useState(1);
  const [resultsLoading, setResultsLoading] = useState(false);

  const [reviewItem, setReviewItem] = useState<EvalResultItem | null>(null);
  const [reviewFaith, setReviewFaith] = useState("1.0");
  const [reviewRel, setReviewRel] = useState("1.0");
  const [reviewNotes, setReviewNotes] = useState("");
  const [savingReview, setSavingReview] = useState(false);

  const loadCases = useCallback(async () => {
    setCasesLoading(true);
    try {
      const res = await apiRequest<PaginatedResponse<EvalCase>>(
        `/api/v1/admin/eval/cases?page=${casesPage}&page_size=10`
      );
      setCases(res.items);
      setCasesTotal(res.total);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Gagal memuat test cases.");
    } finally {
      setCasesLoading(false);
    }
  }, [casesPage]);

  const loadRuns = useCallback(async () => {
    setRunsLoading(true);
    try {
      const res = await apiRequest<PaginatedResponse<EvalRun>>(
        `/api/v1/admin/eval/runs?page=${runsPage}&page_size=10`
      );
      setRuns(res.items);
      setRunsTotal(res.total);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Gagal memuat evaluation runs.");
    } finally {
      setRunsLoading(false);
    }
  }, [runsPage]);

  const loadResults = useCallback(async () => {
    if (!selectedRun) return;
    setResultsLoading(true);
    try {
      const res = await apiRequest<PaginatedResponse<EvalResultItem>>(
        `/api/v1/admin/eval/runs/${selectedRun.id}/results?page=${resultsPage}&page_size=10`
      );
      setResults(res.items);
      setResultsTotal(res.total);
    } finally {
      setResultsLoading(false);
    }
  }, [selectedRun, resultsPage]);

  useEffect(() => {
    loadCases();
    loadRuns();
  }, [loadCases, loadRuns]);

  useEffect(() => {
    if (selectedRun) loadResults();
  }, [selectedRun, loadResults]);

  // Poll runs while any run is queued/running
  useEffect(() => {
    if (!runs.some((r) => r.status === "queued" || r.status === "running")) return;
    const t = setInterval(loadRuns, 4000);
    return () => clearInterval(t);
  }, [runs, loadRuns]);

  const openCreateCase = () => {
    setEditingCase(null);
    setCaseForm({
      question: "",
      expected_answer: "",
      expected_document: "",
      expected_page: "",
      is_in_scope: "true",
      notes: "",
    });
    setCaseModalOpen(true);
  };

  const openEditCase = (c: EvalCase) => {
    setEditingCase(c);
    setCaseForm({
      question: c.question,
      expected_answer: c.expected_answer || "",
      expected_document: c.expected_document || "",
      expected_page: c.expected_page ? String(c.expected_page) : "",
      is_in_scope: c.is_in_scope ? "true" : "false",
      notes: c.notes || "",
    });
    setCaseModalOpen(true);
  };

  const handleSaveCase = async (e: React.FormEvent) => {
    e.preventDefault();
    setSavingCase(true);
    setError(null);
    try {
      const payload = {
        question: caseForm.question.trim(),
        expected_answer: caseForm.expected_answer.trim() || null,
        expected_document: caseForm.expected_document.trim() || null,
        expected_page: caseForm.expected_page.trim() ? Number(caseForm.expected_page) : null,
        is_in_scope: caseForm.is_in_scope === "true",
        notes: caseForm.notes.trim() || null,
      };
      if (editingCase) {
        await apiRequest(`/api/v1/admin/eval/cases/${editingCase.id}`, {
          method: "PATCH",
          body: JSON.stringify(payload),
        });
      } else {
        await apiRequest("/api/v1/admin/eval/cases", {
          method: "POST",
          body: JSON.stringify(payload),
        });
      }
      setCaseModalOpen(false);
      await loadCases();
      setNotice("Test case evaluasi berhasil disimpan.");
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Gagal menyimpan test case.");
    } finally {
      setSavingCase(false);
    }
  };

  const handleDeleteCase = async () => {
    if (!deletingCase) return;
    try {
      await apiRequest(`/api/v1/admin/eval/cases/${deletingCase.id}`, { method: "DELETE" });
      setDeletingCase(null);
      await loadCases();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Gagal menghapus test case.");
    }
  };

  const handleImportCsv = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!csvFile) return;
    setImportingCsv(true);
    setError(null);
    setNotice(null);
    try {
      const fd = new FormData();
      fd.append("file", csvFile);
      const res = await apiRequest<{ imported_count: number; skipped_count: number; errors: string[] }>(
        "/api/v1/admin/eval/cases/import-csv",
        { method: "POST", body: fd }
      );
      setCsvFile(null);
      setNotice(
        `Impor selesai: ${res.imported_count} kasus ditambahkan, ${res.skipped_count} dilewati.`
      );
      await loadCases();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Gagal mengimpor file CSV.");
    } finally {
      setImportingCsv(false);
    }
  };

  const handleStartRun = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!runName.trim()) {
      setError("Berikan nama untuk evaluation run.");
      return;
    }
    setStartingRun(true);
    setError(null);
    setNotice(null);
    try {
      await apiRequest<EvalRun>("/api/v1/admin/eval/runs", {
        method: "POST",
        body: JSON.stringify({
          name: runName.trim(),
          top_k: Number(runTopK),
          similarity_threshold: Number(runThreshold),
          use_llm_judge: runUseLlmJudge,
        }),
      });
      setRunName("");
      setNotice("Evaluation run dijadwalkan di latar belakang.");
      await loadRuns();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Gagal memulai evaluation run.");
    } finally {
      setStartingRun(false);
    }
  };

  const handleSaveManualReview = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!reviewItem) return;
    setSavingReview(true);
    setError(null);
    try {
      await apiRequest(`/api/v1/admin/eval/results/${reviewItem.id}/review`, {
        method: "PATCH",
        body: JSON.stringify({
          manual_faithfulness: Number(reviewFaith),
          manual_relevance: Number(reviewRel),
          manual_review_notes: reviewNotes.trim() || null,
        }),
      });
      setReviewItem(null);
      setNotice("Review manual disimpan dan metrik agregat run diperbarui.");
      await loadResults();
      await loadRuns();
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Gagal menyimpan review manual.");
    } finally {
      setSavingReview(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl md:text-2xl font-semibold tracking-tight text-[var(--text-primary)]">
              Evaluasi Model RAG
            </h1>
            <Badge variant="info">Evaluasi Offline</Badge>
          </div>
          <p className="text-xs text-[var(--text-secondary)] mt-0.5">
            Kelola ground truth buatan manusia, jalankan evaluasi retrieval/sitasi/out-of-scope,
            bandingkan antar run, dan lakukan review manual.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <Button
            variant={tab === "runs" ? "primary" : "secondary"}
            size="sm"
            onClick={() => setTab("runs")}
          >
            Evaluation Runs ({runsTotal})
          </Button>
          <Button
            variant={tab === "cases" ? "primary" : "secondary"}
            size="sm"
            onClick={() => setTab("cases")}
          >
            Test Set ({casesTotal})
          </Button>
        </div>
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

      {tab === "cases" ? (
        <div className="space-y-4">
          {/* Import CSV + Create Case */}
          <div className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-sm font-semibold text-[var(--text-primary)]">
                  Impor Test Set Evaluasi (CSV Ground Truth Manusia)
                </h2>
                <p className="text-xs text-[var(--text-secondary)] mt-0.5">
                  Kolom wajib:{" "}
                  <code className="font-mono">
                    question, expected_answer, expected_document, expected_page, is_in_scope
                  </code>
                </p>
              </div>
              <Button variant="primary" size="sm" onClick={openCreateCase}>
                <Plus className="w-4 h-4" aria-hidden="true" />
                Tambah Test Case
              </Button>
            </div>

            <form onSubmit={handleImportCsv} className="flex flex-wrap items-end gap-3">
              <div className="flex-1 min-w-[220px]">
                <label htmlFor="eval-csv-input" className="sr-only">
                  Pilih file CSV test set
                </label>
                <input
                  id="eval-csv-input"
                  type="file"
                  accept=".csv,text/csv"
                  onChange={(e) => setCsvFile(e.target.files?.[0] || null)}
                  className="h-10 w-full rounded-lg border border-[var(--border-input)] bg-[var(--bg-main)] px-2.5 py-2 text-xs text-[var(--text-primary)]"
                />
              </div>
              <Button type="submit" variant="secondary" isLoading={importingCsv} disabled={!csvFile}>
                <Upload className="w-4 h-4" aria-hidden="true" />
                Impor CSV
              </Button>
            </form>
          </div>

          {/* Test Cases Table */}
          <div className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-4 space-y-3">
            {casesLoading && cases.length === 0 ? (
              <Skeleton className="h-24 w-full" />
            ) : cases.length === 0 ? (
              <EmptyState
                title="Belum ada test case evaluasi"
                description="Tambahkan pertanyaan ground truth buatan manusia atau impor dari file CSV untuk memulai evaluasi."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-sm">
                  <thead>
                    <tr className="border-b border-[var(--border-default)] text-xs text-[var(--text-secondary)]">
                      <th className="py-2 pr-3 font-medium">Pertanyaan</th>
                      <th className="py-2 px-3 font-medium">Cakupan</th>
                      <th className="py-2 px-3 font-medium">Dokumen & Hal. Acuan</th>
                      <th className="py-2 pl-3 font-medium text-right">Aksi</th>
                    </tr>
                  </thead>
                  <tbody>
                    {cases.map((c) => (
                      <tr
                        key={c.id}
                        className="border-b last:border-b-0 border-[var(--border-default)] align-top"
                      >
                        <td className="py-2.5 pr-3">
                          <p className="text-sm text-[var(--text-primary)]">{c.question}</p>
                          {c.expected_answer && (
                            <p className="text-xs text-[var(--text-secondary)] mt-0.5 line-clamp-2">
                              Acuan: {c.expected_answer}
                            </p>
                          )}
                        </td>
                        <td className="py-2.5 px-3">
                          <Badge variant={c.is_in_scope ? "success" : "warning"}>
                            {c.is_in_scope ? "In-scope" : "Out-of-scope"}
                          </Badge>
                        </td>
                        <td className="py-2.5 px-3 text-xs text-[var(--text-secondary)]">
                          {c.expected_document || "—"}
                          {c.expected_page ? ` (Hal. ${c.expected_page})` : ""}
                        </td>
                        <td className="py-2.5 pl-3 text-right whitespace-nowrap">
                          <div className="inline-flex gap-1.5">
                            <Button variant="secondary" size="sm" onClick={() => openEditCase(c)}>
                              Ubah
                            </Button>
                            <Button variant="danger" size="sm" onClick={() => setDeletingCase(c)}>
                              <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                            </Button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <Pagination total={casesTotal} page={casesPage} pageSize={10} onPageChange={setCasesPage} />
          </div>
        </div>
      ) : (
        <div className="space-y-5">
          {/* Start New Eval Run */}
          <form
            onSubmit={handleStartRun}
            className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-4 space-y-3"
          >
            <h2 className="text-sm font-semibold text-[var(--text-primary)]">
              Jalankan Evaluasi Baru
            </h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 items-end">
              <div className="lg:col-span-2">
                <Input
                  label="Nama Run"
                  placeholder="Contoh: Baseline BGE-M3 th=0.65"
                  value={runName}
                  onChange={(e) => setRunName(e.target.value)}
                  required
                />
              </div>
              <Input
                label="Top-K"
                type="number"
                min={1}
                max={20}
                value={runTopK}
                onChange={(e) => setRunTopK(e.target.value)}
              />
              <Input
                label="Threshold"
                type="number"
                min={0}
                max={1}
                step={0.01}
                value={runThreshold}
                onChange={(e) => setRunThreshold(e.target.value)}
              />
              <div className="pb-1">
                <Button
                  type="submit"
                  variant="primary"
                  isLoading={startingRun}
                  disabled={casesTotal === 0}
                  className="w-full"
                >
                  <Play className="w-4 h-4" aria-hidden="true" />
                  Mulai Run
                </Button>
              </div>
            </div>
            <label className="inline-flex items-center gap-2 text-xs text-[var(--text-secondary)] cursor-pointer">
              <input
                type="checkbox"
                checked={runUseLlmJudge}
                onChange={(e) => setRunUseLlmJudge(e.target.checked)}
                className="rounded border-[var(--border-input)]"
              />
              Aktifkan penilaian faithfulness & relevance otomatis oleh LLM (akan diberi label
              &ldquo;dinilai LLM&rdquo; dan dapat ditimpa lewat review manual)
            </label>
          </form>

          {/* Runs Comparison Table */}
          <section className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-4 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-base font-semibold text-[var(--text-primary)]">
                Perbandingan Antar Evaluation Run
              </h2>
              <Button variant="secondary" size="sm" onClick={loadRuns} isLoading={runsLoading}>
                <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
                Refresh
              </Button>
            </div>

            {runsLoading && runs.length === 0 ? (
              <Skeleton className="h-28 w-full" />
            ) : runs.length === 0 ? (
              <EmptyState
                title="Belum ada evaluation run"
                description="Tambahkan test set di tab Test Set, lalu jalankan evaluasi pertama untuk melihat metrik retrieval, sitasi, out-of-scope, dan latensi."
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="border-b border-[var(--border-default)] text-[var(--text-secondary)]">
                      <th className="py-2 pr-3 font-medium">Run & Konfigurasi</th>
                      <th className="py-2 px-2 font-medium">Status</th>
                      <th className="py-2 px-2 font-medium">Hit@k / Rec / MRR</th>
                      <th className="py-2 px-2 font-medium">Sitasi (Dok / Hal)</th>
                      <th className="py-2 px-2 font-medium">OOS (Prec / Rec / FA / FR)</th>
                      <th className="py-2 px-2 font-medium">Faith / Rel</th>
                      <th className="py-2 px-2 font-medium">Latensi (Avg / P95)</th>
                      <th className="py-2 pl-2 font-medium text-right">Detail</th>
                    </tr>
                  </thead>
                  <tbody>
                    {runs.map((r) => {
                      const m = r.metrics_json || {};
                      const c = r.config_json || {};
                      return (
                        <tr
                          key={r.id}
                          className="border-b last:border-b-0 border-[var(--border-default)] align-top"
                        >
                          <td className="py-3 pr-3 min-w-[180px]">
                            <p className="font-semibold text-sm text-[var(--text-primary)]">
                              {r.name}
                            </p>
                            <p className="font-mono text-[11px] text-[var(--text-secondary)] mt-0.5">
                              {c.gemini_model || "—"} · k={c.top_k ?? "—"} · th=
                              {c.similarity_threshold ?? "—"} · chunk={c.chunk_size_tokens ?? "—"}
                            </p>
                            {r.error_message && (
                              <p className="text-[var(--semantic-danger)] mt-1">
                                {r.error_message}
                              </p>
                            )}
                          </td>
                          <td className="py-3 px-2">
                            <Badge variant={runStatusVariant(r.status)}>{r.status}</Badge>
                          </td>
                          <td className="py-3 px-2 font-mono whitespace-nowrap">
                            {fmtPct(m.hit_at_k)} / {fmtPct(m.recall_at_k)} / {fmtNum(m.mrr)}
                          </td>
                          <td className="py-3 px-2 font-mono whitespace-nowrap">
                            {fmtPct(m.citation_doc_accuracy)} / {fmtPct(m.citation_page_accuracy)}
                          </td>
                          <td className="py-3 px-2 font-mono whitespace-nowrap">
                            {fmtPct(m.oos_precision)} / {fmtPct(m.oos_recall)} · FA:
                            {m.false_accept_count ?? 0} · FR:{m.false_reject_count ?? 0}
                          </td>
                          <td className="py-3 px-2 whitespace-nowrap">
                            <div className="font-mono">
                              {fmtNum(m.avg_faithfulness, 2)} / {fmtNum(m.avg_relevance, 2)}
                            </div>
                            <div className="flex flex-wrap gap-1 mt-1">
                              {(m.llm_judged_count ?? 0) > 0 && (
                                <Badge variant="info">dinilai LLM ({m.llm_judged_count})</Badge>
                              )}
                              {(m.manual_reviewed_count ?? 0) > 0 && (
                                <Badge variant="success">
                                  manual ({m.manual_reviewed_count})
                                </Badge>
                              )}
                            </div>
                          </td>
                          <td className="py-3 px-2 font-mono whitespace-nowrap">
                            {m.avg_latency_ms != null ? `${Math.round(m.avg_latency_ms)} ms` : "—"} /{" "}
                            {m.p95_latency_ms != null ? `${Math.round(m.p95_latency_ms)} ms` : "—"}
                          </td>
                          <td className="py-3 pl-2 text-right">
                            <Button
                              variant="secondary"
                              size="sm"
                              onClick={() => {
                                setSelectedRun(r);
                                setResultsPage(1);
                              }}
                              disabled={r.status !== "completed"}
                            >
                              Hasil
                            </Button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
            <Pagination total={runsTotal} page={runsPage} pageSize={10} onPageChange={setRunsPage} />
          </section>

          {/* Detailed Per-Case Results & Manual Review */}
          {selectedRun && (
            <section className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-4 space-y-3">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-base font-semibold text-[var(--text-primary)]">
                  Detail Hasil — {selectedRun.name}
                </h2>
                <Button variant="ghost" size="sm" onClick={() => setSelectedRun(null)}>
                  Tutup Detail
                </Button>
              </div>

              {resultsLoading ? (
                <Skeleton className="h-24 w-full" />
              ) : (
                <div className="space-y-3">
                  {results.map((item) => {
                    const hasManual =
                      item.manual_faithfulness !== null || item.manual_relevance !== null;
                    return (
                      <div
                        key={item.id}
                        className="rounded-lg border border-[var(--border-default)] bg-[var(--bg-main)] p-3 space-y-2 text-xs"
                      >
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <p className="font-semibold text-sm text-[var(--text-primary)]">
                            {item.question_snapshot}
                          </p>
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Badge variant={item.is_in_scope_expected ? "info" : "neutral"}>
                              Target: {item.is_in_scope_expected ? "In-scope" : "Out-of-scope"}
                            </Badge>
                            <Badge
                              variant={
                                item.is_in_scope_expected === item.predicted_in_scope
                                  ? "success"
                                  : "danger"
                              }
                            >
                              Prediksi: {item.predicted_in_scope ? "In-scope" : "Out-of-scope"}
                            </Badge>
                            <Badge variant="neutral">
                              <span className="font-mono">{item.latency_ms} ms</span>
                            </Badge>
                          </div>
                        </div>

                        <p className="text-[var(--text-primary)] leading-relaxed whitespace-pre-wrap">
                          <strong>Jawaban Aktual:</strong> {item.actual_answer}
                        </p>

                        {item.expected_answer_snapshot && (
                          <p className="text-[var(--text-secondary)]">
                            <strong>Acuan Manusia:</strong> {item.expected_answer_snapshot}
                          </p>
                        )}

                        <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-[var(--border-default)]">
                          <div className="flex flex-wrap items-center gap-2 font-mono text-[11px]">
                            <span>Hit@k: {item.hit_at_k === null ? "—" : item.hit_at_k ? "Ya" : "Tidak"}</span>
                            <span>MRR: {fmtNum(item.reciprocal_rank, 2)}</span>
                            <span>
                              Sitasi Dok:{" "}
                              {item.citation_doc_match === null
                                ? "—"
                                : item.citation_doc_match
                                  ? "Cocok"
                                  : "Tidak"}
                            </span>
                            {item.llm_faithfulness != null && (
                              <Badge variant="info">
                                dinilai LLM · F:{item.llm_faithfulness.toFixed(2)} R:
                                {(item.llm_relevance ?? 0).toFixed(2)}
                              </Badge>
                            )}
                            {hasManual && (
                              <Badge variant="success">
                                review manual · F:{(item.manual_faithfulness ?? 0).toFixed(2)} R:
                                {(item.manual_relevance ?? 0).toFixed(2)}
                              </Badge>
                            )}
                          </div>

                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() => {
                              setReviewItem(item);
                              setReviewFaith(
                                String(item.manual_faithfulness ?? item.llm_faithfulness ?? 1.0)
                              );
                              setReviewRel(
                                String(item.manual_relevance ?? item.llm_relevance ?? 1.0)
                              );
                              setReviewNotes(item.manual_review_notes || "");
                            }}
                          >
                            <CheckSquare className="w-3.5 h-3.5" aria-hidden="true" />
                            Review Manual
                          </Button>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}

              <Pagination
                total={resultsTotal}
                page={resultsPage}
                pageSize={10}
                onPageChange={setResultsPage}
              />
            </section>
          )}
        </div>
      )}

      {/* Create/Edit Eval Case Modal */}
      <Modal
        open={caseModalOpen}
        onClose={() => setCaseModalOpen(false)}
        title={editingCase ? "Ubah Test Case Evaluasi" : "Tambah Test Case Evaluasi"}
        description="Ground truth wajib disusun oleh manusia berdasarkan dokumen akademik resmi."
      >
        <form onSubmit={handleSaveCase} className="space-y-3">
          <Textarea
            label="Pertanyaan"
            rows={2}
            value={caseForm.question}
            onChange={(e) => setCaseForm((p) => ({ ...p, question: e.target.value }))}
            required
          />
          <Select
            label="Status Cakupan"
            value={caseForm.is_in_scope}
            onChange={(e) => setCaseForm((p) => ({ ...p, is_in_scope: e.target.value }))}
          >
            <option value="true">In-scope (ada di dokumen)</option>
            <option value="false">Out-of-scope (tidak ada di dokumen)</option>
          </Select>
          <Textarea
            label="Jawaban Acuan Manusia (opsional)"
            rows={3}
            value={caseForm.expected_answer}
            onChange={(e) => setCaseForm((p) => ({ ...p, expected_answer: e.target.value }))}
          />
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="sm:col-span-2">
              <Input
                label="Nama Dokumen Acuan (opsional)"
                value={caseForm.expected_document}
                onChange={(e) => setCaseForm((p) => ({ ...p, expected_document: e.target.value }))}
              />
            </div>
            <Input
              label="Halaman Acuan"
              type="number"
              min={1}
              value={caseForm.expected_page}
              onChange={(e) => setCaseForm((p) => ({ ...p, expected_page: e.target.value }))}
            />
          </div>
          <Input
            label="Catatan (opsional)"
            value={caseForm.notes}
            onChange={(e) => setCaseForm((p) => ({ ...p, notes: e.target.value }))}
          />
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" size="sm" onClick={() => setCaseModalOpen(false)}>
              Batal
            </Button>
            <Button type="submit" variant="primary" size="sm" isLoading={savingCase}>
              Simpan
            </Button>
          </div>
        </form>
      </Modal>

      {/* Manual Review Modal */}
      <Modal
        open={Boolean(reviewItem)}
        onClose={() => setReviewItem(null)}
        title="Review Manual Hasil Evaluasi"
        description="Penilaian manual menimpa skor otomatis LLM dalam perhitungan metrik agregat run."
      >
        <form onSubmit={handleSaveManualReview} className="space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <Input
              label="Faithfulness (0.0 – 1.0)"
              type="number"
              min={0}
              max={1}
              step={0.05}
              value={reviewFaith}
              onChange={(e) => setReviewFaith(e.target.value)}
              required
            />
            <Input
              label="Relevance (0.0 – 1.0)"
              type="number"
              min={0}
              max={1}
              step={0.05}
              value={reviewRel}
              onChange={(e) => setReviewRel(e.target.value)}
              required
            />
          </div>
          <Textarea
            label="Catatan Reviewer"
            rows={3}
            value={reviewNotes}
            onChange={(e) => setReviewNotes(e.target.value)}
          />
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="secondary" size="sm" onClick={() => setReviewItem(null)}>
              Batal
            </Button>
            <Button type="submit" variant="primary" size="sm" isLoading={savingReview}>
              Simpan Review
            </Button>
          </div>
        </form>
      </Modal>

      <ConfirmDialog
        open={Boolean(deletingCase)}
        onClose={() => setDeletingCase(null)}
        onConfirm={handleDeleteCase}
        title="Hapus Test Case"
        message={`Hapus test case "${deletingCase?.question || ""}"? Snapshot pada evaluation run lama tetap tersimpan.`}
        confirmLabel="Ya, Hapus"
      />
    </div>
  );
}
