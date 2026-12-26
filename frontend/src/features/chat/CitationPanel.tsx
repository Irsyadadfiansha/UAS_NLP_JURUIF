"use client";

import React, { useEffect } from "react";
import { BookOpen, FileText, X } from "lucide-react";
import { Badge } from "@/components/ui/Badge";
import type { Citation } from "@/lib/types";

export function CitationPanel({
  citation,
  allCitations,
  onSelect,
  onClose,
}: {
  citation: Citation | null;
  allCitations: Citation[];
  onSelect: (c: Citation) => void;
  onClose: () => void;
}) {
  useEffect(() => {
    if (!citation) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [citation, onClose]);

  if (!citation) return null;

  const pageLabel =
    citation.page_start === citation.page_end
      ? `Halaman ${citation.page_start}`
      : `Halaman ${citation.page_start}–${citation.page_end}`;

  const panelContent = (
    <div className="flex flex-col h-full bg-[var(--bg-surface)] text-[var(--text-primary)]">
      <div className="flex items-center justify-between gap-2 px-4 py-3 border-b border-[var(--border-default)]">
        <div className="flex items-center gap-2 min-w-0">
          <BookOpen className="w-4 h-4 shrink-0 text-[var(--text-secondary)]" aria-hidden="true" />
          <h2 className="text-sm font-semibold truncate">Rujukan Dokumen</h2>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Tutup panel rujukan"
          className="p-1.5 rounded-lg text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-user-bubble)] cursor-pointer"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      {allCitations.length > 1 && (
        <div className="flex flex-wrap gap-1.5 px-4 py-2.5 border-b border-[var(--border-default)]">
          {allCitations.map((item, idx) => {
            const active = item.chunk_code === citation.chunk_code;
            return (
              <button
                key={`${item.chunk_code}-${idx}`}
                type="button"
                onClick={() => onSelect(item)}
                className={`px-2.5 py-1 rounded-lg text-xs font-medium border transition-colors cursor-pointer ${
                  active
                    ? "bg-[var(--accent-muted)] border-[var(--accent-primary)] text-[var(--text-primary)]"
                    : "bg-[var(--bg-main)] border-[var(--border-default)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                }`}
              >
                Sumber {idx + 1} · Hal. {item.page_start}
              </button>
            );
          })}
        </div>
      )}

      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        <div className="space-y-2">
          <div className="flex items-start gap-2">
            <FileText className="w-4 h-4 shrink-0 mt-0.5 text-[var(--text-secondary)]" aria-hidden="true" />
            <h3 className="text-sm font-semibold leading-snug text-[var(--text-primary)]">
              {citation.document_title}
            </h3>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            <Badge variant="neutral">{pageLabel}</Badge>
            <Badge variant="neutral">
              <span className="font-mono">{citation.chunk_code}</span>
            </Badge>
            <Badge variant="info">
              Skor similarity:{" "}
              <span className="font-mono">{citation.similarity_score.toFixed(4)}</span>
            </Badge>
          </div>

          {citation.section_title && (
            <div className="pt-1">
              <p className="text-xs text-[var(--text-secondary)]">Bagian / Pasal</p>
              <p className="text-xs font-medium text-[var(--text-primary)] mt-0.5">
                {citation.section_title}
              </p>
            </div>
          )}
        </div>

        <div className="border-t border-[var(--border-default)] pt-3 space-y-1.5">
          <p className="text-xs font-medium text-[var(--text-secondary)]">
            Kutipan Potongan Dokumen
          </p>
          <blockquote className="rounded-lg border border-[var(--border-default)] bg-[var(--bg-main)] p-3 text-xs md:text-sm leading-relaxed text-[var(--text-primary)] whitespace-pre-wrap">
            {citation.excerpt}
          </blockquote>
        </div>

        <p className="text-xs text-[var(--text-secondary)] leading-relaxed">
          Skor similarity menunjukkan kedekatan vektor saat retrieval, bukan jaminan kebenaran
          mutlak. Selalu verifikasi pada dokumen akademik resmi.
        </p>
      </div>
    </div>
  );

  return (
    <>
      {/* Desktop right side panel */}
      <aside
        aria-label="Panel rujukan dokumen"
        className="hidden lg:flex lg:w-96 xl:w-[420px] shrink-0 border-l border-[var(--border-default)] h-full"
      >
        <div className="w-full h-full">{panelContent}</div>
      </aside>

      {/* Mobile / tablet slide-over drawer */}
      <div
        className="lg:hidden fixed inset-0 z-40 flex justify-end bg-black/60"
        role="dialog"
        aria-modal="true"
        aria-label="Panel rujukan dokumen"
        onMouseDown={(e) => {
          if (e.target === e.currentTarget) onClose();
        }}
      >
        <div className="w-full max-w-sm h-full shadow-lg border-l border-[var(--border-default)]">
          {panelContent}
        </div>
      </div>
    </>
  );
}
