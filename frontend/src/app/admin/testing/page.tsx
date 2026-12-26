"use client";

import React, { useEffect, useState } from "react";
import { Play } from "lucide-react";
import { AlertBanner } from "@/components/ui/AlertBanner";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Input, Textarea } from "@/components/ui/FormFields";
import { SafeMarkdown } from "@/components/ui/SafeMarkdown";
import { ApiClientError, apiRequest } from "@/lib/api";
import type { HealthResponse, TestingQueryResponse } from "@/lib/types";

export default function AdminTestingPage() {
  const [question, setQuestion] = useState("");
  const [topK, setTopK] = useState("7");
  const [threshold, setThreshold] = useState("0.50");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<TestingQueryResponse | null>(null);

  useEffect(() => {
    apiRequest<HealthResponse>("/api/v1/health")
      .then((h) => {
        setTopK(String(h.retrieval_top_k));
        setThreshold(String(h.similarity_threshold));
      })
      .catch(() => {});
  }, []);

  const handleRun = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!question.trim()) {
      setError("Masukkan pertanyaan uji terlebih dahulu.");
      return;
    }
    const parsedTopK = Number(topK);
    const parsedThreshold = Number(threshold);
    if (!Number.isInteger(parsedTopK) || parsedTopK < 1 || parsedTopK > 20) {
      setError("Nilai top-k harus bilangan bulat antara 1 dan 20.");
      return;
    }
    if (Number.isNaN(parsedThreshold) || parsedThreshold < 0 || parsedThreshold > 1) {
      setError("Nilai threshold harus antara 0.00 dan 1.00.");
      return;
    }

    setRunning(true);
    setError(null);
    try {
      const data = await apiRequest<TestingQueryResponse>("/api/v1/admin/testing/query", {
        method: "POST",
        body: JSON.stringify({
          question: question.trim(),
          top_k: parsedTopK,
          similarity_threshold: parsedThreshold,
        }),
      });
      setResult(data);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Gagal menjalankan pengujian chatbot.");
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl md:text-2xl font-semibold tracking-tight text-[var(--text-primary)]">
          Pengujian Chatbot (RAG Inspector)
        </h1>
        <p className="text-xs text-[var(--text-secondary)] mt-0.5">
          Uji pertanyaan dengan override sementara parameter retrieval untuk memeriksa chunk
          terambil, skor similarity, konteks final, jawaban, dan sitasi.
        </p>
      </div>

      {error && <AlertBanner variant="danger">{error}</AlertBanner>}

      <form
        onSubmit={handleRun}
        className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-4 space-y-4"
      >
        <Textarea
          label="Pertanyaan Uji"
          rows={3}
          placeholder="Masukkan pertanyaan mahasiswa untuk menguji retrieval dan generation..."
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          charCount={{ current: question.length, max: 1000 }}
        />

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 items-end">
          <Input
            label="Top-K Retrieval (sementara)"
            type="number"
            min={1}
            max={20}
            step={1}
            value={topK}
            onChange={(e) => setTopK(e.target.value)}
            helperText="Jumlah chunk kandidat (1–20)"
          />
          <Input
            label="Similarity Threshold (sementara)"
            type="number"
            min={0}
            max={1}
            step={0.01}
            value={threshold}
            onChange={(e) => setThreshold(e.target.value)}
            helperText="Batas minimum out-of-scope lapis 1"
          />
          <div className="pb-5">
            <Button type="submit" variant="primary" isLoading={running} className="w-full">
              <Play className="w-4 h-4" aria-hidden="true" />
              Jalankan Uji RAG
            </Button>
          </div>
        </div>
      </form>

      {result && (
        <div className="space-y-5">
          {/* Summary Metadata */}
          <section className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-base font-semibold text-[var(--text-primary)]">Hasil Jawaban</h2>
              <div className="flex flex-wrap items-center gap-1.5">
                <Badge variant={result.is_out_of_scope ? "warning" : "success"}>
                  {result.is_out_of_scope
                    ? `Out-of-scope (${result.out_of_scope_reason || "rejected"})`
                    : "In-scope"}
                </Badge>
                {result.max_similarity != null && (
                  <Badge variant="info">
                    Skor similarity maks:{" "}
                    <span className="font-mono">{result.max_similarity.toFixed(4)}</span>
                  </Badge>
                )}
                {result.model_version && (
                  <Badge variant="neutral">
                    <span className="font-mono">{result.model_version}</span>
                  </Badge>
                )}
                <Badge variant="neutral">
                  <span className="font-mono">{result.latency_ms} ms</span>
                </Badge>
              </div>
            </div>

            <div className="rounded-lg border border-[var(--border-default)] bg-[var(--bg-main)] p-4">
              <SafeMarkdown content={result.answer} />
            </div>

            {result.citations.length > 0 && (
              <div className="space-y-1.5">
                <p className="text-xs font-medium text-[var(--text-secondary)]">
                  Sitasi Tervalidasi Database ({result.citations.length})
                </p>
                <div className="flex flex-wrap gap-2">
                  {result.citations.map((c) => (
                    <div
                      key={c.chunk_code}
                      className="rounded-lg border border-[var(--border-default)] bg-[var(--bg-main)] px-3 py-1.5 text-xs"
                    >
                      <span className="font-semibold text-[var(--text-primary)]">
                        {c.document_title}
                      </span>{" "}
                      <span className="font-mono text-[var(--text-secondary)]">
                        · Hal. {c.page_start === c.page_end ? c.page_start : `${c.page_start}–${c.page_end}`} ·{" "}
                        {c.chunk_code} · sim {c.similarity_score.toFixed(4)}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </section>

          {/* Retrieved Chunks */}
          <section className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-4 space-y-3">
            <h2 className="text-base font-semibold text-[var(--text-primary)]">
              Chunk Terambil ({result.retrieved_chunks.length})
            </h2>
            {result.retrieved_chunks.length === 0 ? (
              <p className="text-xs text-[var(--text-secondary)]">
                Tidak ada chunk yang terambil dari dokumen aktif.
              </p>
            ) : (
              <div className="space-y-2.5">
                {result.retrieved_chunks.map((c, idx) => {
                  const aboveThreshold = c.similarity_score >= result.similarity_threshold;
                  return (
                    <div
                      key={c.chunk_id}
                      className="rounded-lg border border-[var(--border-default)] bg-[var(--bg-main)] p-3 space-y-2"
                    >
                      <div className="flex flex-wrap items-center gap-1.5">
                        <Badge variant="neutral">#{idx + 1}</Badge>
                        <Badge variant={aboveThreshold ? "success" : "warning"}>
                          Skor similarity:{" "}
                          <span className="font-mono">{c.similarity_score.toFixed(4)}</span>
                        </Badge>
                        <Badge variant={c.selected_for_context ? "info" : "neutral"}>
                          {c.selected_for_context ? "Masuk Konteks" : "Tidak Dipakai"}
                        </Badge>
                        <Badge variant="neutral">
                          <span className="font-mono">{c.chunk_code}</span>
                        </Badge>
                        <span className="text-xs font-medium text-[var(--text-primary)]">
                          {c.document_title} (Hal. {c.page_start}
                          {c.page_end !== c.page_start ? `–${c.page_end}` : ""})
                        </span>
                      </div>
                      {c.section_title && (
                        <p className="text-xs text-[var(--text-secondary)]">
                          Bagian: {c.section_title}
                        </p>
                      )}
                      <p className="text-xs leading-relaxed whitespace-pre-wrap text-[var(--text-primary)]">
                        {c.content}
                      </p>
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          {/* Final Assembled Context */}
          <section className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-4 space-y-2">
            <h2 className="text-base font-semibold text-[var(--text-primary)]">
              Konteks Final Dikirim ke LLM
            </h2>
            {result.final_context ? (
              <pre className="rounded-lg border border-[var(--border-default)] bg-[var(--bg-main)] p-3 text-xs font-mono whitespace-pre-wrap overflow-x-auto max-h-80 text-[var(--text-primary)]">
                {result.final_context}
              </pre>
            ) : (
              <p className="text-xs text-[var(--text-secondary)]">
                LLM tidak dipanggil karena ditolak pada out-of-scope lapis 1 atau belum ada dokumen
                aktif.
              </p>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
