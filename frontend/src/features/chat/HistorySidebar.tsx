"use client";

import React, { useState } from "react";
import { Check, MessageSquare, Pencil, Plus, Search, Trash2, X } from "lucide-react";
import { Button } from "@/components/ui/Button";
import { ConfirmDialog } from "@/components/ui/Modal";
import { Skeleton } from "@/components/ui/Feedback";
import type { ConversationSummary } from "@/lib/types";

export function HistorySidebar({
  openMobile,
  onCloseMobile,
  conversations,
  loading,
  activeId,
  search,
  onSearchChange,
  onNewChat,
  onSelectConversation,
  onRenameConversation,
  onDeleteConversation,
}: {
  openMobile: boolean;
  onCloseMobile: () => void;
  conversations: ConversationSummary[];
  loading: boolean;
  activeId: string | null;
  search: string;
  onSearchChange: (val: string) => void;
  onNewChat: () => void;
  onSelectConversation: (id: string) => void;
  onRenameConversation: (id: string, title: string) => Promise<void>;
  onDeleteConversation: (id: string) => Promise<void>;
}) {
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingTitle, setEditingTitle] = useState("");
  const [savingRename, setSavingRename] = useState(false);

  const [deletingConv, setDeletingConv] = useState<ConversationSummary | null>(null);
  const [deleting, setDeleting] = useState(false);

  const handleSaveRename = async (id: string) => {
    const trimmed = editingTitle.trim();
    if (!trimmed) return;
    setSavingRename(true);
    try {
      await onRenameConversation(id, trimmed);
      setEditingId(null);
    } finally {
      setSavingRename(false);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deletingConv) return;
    setDeleting(true);
    try {
      await onDeleteConversation(deletingConv.id);
      setDeletingConv(null);
    } finally {
      setDeleting(false);
    }
  };

  const sidebarInner = (
    <div className="flex flex-col h-full bg-[var(--bg-surface)] text-[var(--text-primary)]">
      <div className="p-3 border-b border-[var(--border-default)] space-y-2.5">
        <div className="flex items-center justify-between gap-2">
          <Button
            variant="primary"
            size="sm"
            onClick={() => {
              onNewChat();
              onCloseMobile();
            }}
            className="flex-1 justify-center"
          >
            <Plus className="w-4 h-4" aria-hidden="true" />
            Percakapan Baru
          </Button>
          <button
            type="button"
            onClick={onCloseMobile}
            aria-label="Tutup daftar riwayat"
            className="md:hidden p-1.5 rounded-lg text-[var(--text-secondary)] hover:bg-[var(--bg-user-bubble)] cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="relative">
          <Search
            className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-[var(--text-secondary)]"
            aria-hidden="true"
          />
          <input
            type="search"
            value={search}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="Cari riwayat percakapan..."
            aria-label="Cari riwayat percakapan"
            className="w-full h-8 pl-8 pr-2.5 text-xs rounded-lg border border-[var(--border-input)] bg-[var(--bg-main)] text-[var(--text-primary)] placeholder:text-[var(--text-secondary)]"
          />
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-2 space-y-1">
        {loading ? (
          <div className="space-y-2 p-2">
            <Skeleton className="h-9 w-full" />
            <Skeleton className="h-9 w-full" />
            <Skeleton className="h-9 w-4/5" />
          </div>
        ) : conversations.length === 0 ? (
          <div className="px-3 py-8 text-center">
            <MessageSquare
              className="w-5 h-5 mx-auto mb-2 text-[var(--text-secondary)]"
              aria-hidden="true"
            />
            <p className="text-xs font-medium text-[var(--text-primary)]">Belum ada riwayat</p>
            <p className="text-xs text-[var(--text-secondary)] mt-0.5">
              Mulai percakapan baru untuk menyimpannya di sini.
            </p>
          </div>
        ) : (
          conversations.map((conv) => {
            const isActive = conv.id === activeId;
            const isEditing = editingId === conv.id;

            return (
              <div
                key={conv.id}
                className={`group flex items-center gap-1 rounded-lg px-2 py-2 border transition-colors ${
                  isActive
                    ? "bg-[var(--accent-muted)] border-[var(--accent-primary)]"
                    : "border-transparent hover:bg-[var(--bg-user-bubble)]"
                }`}
              >
                {isEditing ? (
                  <form
                    className="flex items-center gap-1 w-full"
                    onSubmit={(e) => {
                      e.preventDefault();
                      handleSaveRename(conv.id);
                    }}
                  >
                    <input
                      type="text"
                      value={editingTitle}
                      onChange={(e) => setEditingTitle(e.target.value)}
                      maxLength={200}
                      autoFocus
                      aria-label="Judul percakapan baru"
                      className="flex-1 min-w-0 h-7 px-2 text-xs rounded border border-[var(--border-input)] bg-[var(--bg-main)] text-[var(--text-primary)]"
                    />
                    <button
                      type="submit"
                      disabled={savingRename}
                      aria-label="Simpan judul"
                      className="p-1 rounded text-[var(--semantic-success)] hover:bg-[var(--bg-main)] cursor-pointer"
                    >
                      <Check className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => setEditingId(null)}
                      aria-label="Batal ubah judul"
                      className="p-1 rounded text-[var(--text-secondary)] hover:bg-[var(--bg-main)] cursor-pointer"
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>
                  </form>
                ) : (
                  <>
                    <button
                      type="button"
                      onClick={() => {
                        onSelectConversation(conv.id);
                        onCloseMobile();
                      }}
                      className="flex-1 min-w-0 text-left cursor-pointer"
                    >
                      <p className="text-xs font-medium truncate text-[var(--text-primary)]">
                        {conv.title}
                      </p>
                      <p className="text-[11px] text-[var(--text-secondary)] mt-0.5">
                        {conv.message_count} pesan
                      </p>
                    </button>
                    <div className="flex items-center gap-0.5 shrink-0 opacity-80 group-hover:opacity-100">
                      <button
                        type="button"
                        onClick={() => {
                          setEditingId(conv.id);
                          setEditingTitle(conv.title);
                        }}
                        aria-label={`Ubah judul ${conv.title}`}
                        title="Ubah judul"
                        className="p-1 rounded text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-main)] cursor-pointer"
                      >
                        <Pencil className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => setDeletingConv(conv)}
                        aria-label={`Hapus percakapan ${conv.title}`}
                        title="Hapus percakapan"
                        className="p-1 rounded text-[var(--text-secondary)] hover:text-[var(--semantic-danger)] hover:bg-[var(--bg-main)] cursor-pointer"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </>
                )}
              </div>
            );
          })
        )}
      </div>

      <ConfirmDialog
        open={Boolean(deletingConv)}
        onClose={() => setDeletingConv(null)}
        onConfirm={handleConfirmDelete}
        isLoading={deleting}
        title="Hapus Percakapan"
        message={`Apakah Anda yakin ingin menghapus percakapan "${deletingConv?.title || ""}"? Riwayat pesan pada percakapan ini akan dihapus permanen.`}
        confirmLabel="Ya, Hapus"
      />
    </div>
  );

  return (
    <>
      <aside
        aria-label="Riwayat percakapan"
        className="hidden md:flex md:w-72 shrink-0 border-r border-[var(--border-default)] h-full"
      >
        <div className="w-full h-full">{sidebarInner}</div>
      </aside>

      {openMobile && (
        <div
          className="md:hidden fixed inset-0 z-40 flex bg-black/60"
          role="dialog"
          aria-modal="true"
          aria-label="Riwayat percakapan"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) onCloseMobile();
          }}
        >
          <div className="w-72 max-w-[85vw] h-full shadow-lg border-r border-[var(--border-default)]">
            {sidebarInner}
          </div>
        </div>
      )}
    </>
  );
}
