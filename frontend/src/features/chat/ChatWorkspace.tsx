"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  BookOpen,
  FileText,
  LogIn,
  LogOut,
  Menu,
  Plus,
  Send,
  ShieldCheck,
} from "lucide-react";
import { AlertBanner } from "@/components/ui/AlertBanner";
import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { SafeMarkdown } from "@/components/ui/SafeMarkdown";
import { Skeleton } from "@/components/ui/Feedback";
import { ThemeToggle } from "@/components/ui/ThemeToggle";
import { ApiClientError, apiRequest, streamChat } from "@/lib/api";
import { useAuth } from "@/lib/auth-context";
import type {
  ChatMessage,
  Citation,
  ConversationDetail,
  ConversationSummary,
  HealthResponse,
  PaginatedResponse,
  StarterPrompt,
} from "@/lib/types";
import { CitationPanel } from "./CitationPanel";
import { HistorySidebar } from "./HistorySidebar";

export function ChatWorkspace() {
  const { user, loading: authLoading, logout } = useAuth();

  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [starterPrompts, setStarterPrompts] = useState<StarterPrompt[]>([]);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [convsLoading, setConvsLoading] = useState(false);
  const [convSearch, setConvSearch] = useState("");
  const [activeConvId, setActiveConvId] = useState<string | null>(null);

  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [loadingConvDetail, setLoadingConvDetail] = useState(false);
  const [input, setInput] = useState("");
  const [isSending, setIsSending] = useState(false);
  const [globalError, setGlobalError] = useState<{ code: string; message: string } | null>(null);

  const [selectedCitation, setSelectedCitation] = useState<Citation | null>(null);
  const [selectedCitationGroup, setSelectedCitationGroup] = useState<Citation[]>([]);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);

  const bottomRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const abortRef = useRef<AbortController | null>(null);

  const maxQuestionLen = health?.max_question_length || 1000;

  useEffect(() => {
    apiRequest<HealthResponse>("/api/v1/health")
      .then(setHealth)
      .catch(() => setHealth(null));
    apiRequest<{ items: StarterPrompt[] }>("/api/v1/starter-prompts")
      .then((res) => setStarterPrompts(res.items || []))
      .catch(() => setStarterPrompts([]));
  }, []);

  const loadConversations = useCallback(
    async (searchTerm = "") => {
      if (!user) {
        setConversations([]);
        return;
      }
      setConvsLoading(true);
      try {
        const params = new URLSearchParams({ page: "1", page_size: "50" });
        if (searchTerm.trim()) params.set("search", searchTerm.trim());
        const data = await apiRequest<PaginatedResponse<ConversationSummary>>(
          `/api/v1/conversations?${params.toString()}`
        );
        setConversations(data.items);
      } catch {
        setConversations([]);
      } finally {
        setConvsLoading(false);
      }
    },
    [user]
  );

  useEffect(() => {
    if (!authLoading) {
      loadConversations(convSearch);
    }
  }, [authLoading, user, convSearch, loadConversations]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const handleNewChat = () => {
    abortRef.current?.abort();
    setActiveConvId(null);
    setMessages([]);
    setSelectedCitation(null);
    setSelectedCitationGroup([]);
    setGlobalError(null);
    textareaRef.current?.focus();
  };

  const handleSelectConversation = async (id: string) => {
    abortRef.current?.abort();
    setActiveConvId(id);
    setSelectedCitation(null);
    setSelectedCitationGroup([]);
    setGlobalError(null);
    setLoadingConvDetail(true);
    try {
      const detail = await apiRequest<ConversationDetail>(`/api/v1/conversations/${id}`);
      setMessages(detail.messages || []);
    } catch (err) {
      const message =
        err instanceof ApiClientError ? err.message : "Gagal memuat riwayat percakapan.";
      setGlobalError({ code: "LOAD_ERROR", message });
    } finally {
      setLoadingConvDetail(false);
    }
  };

  const handleRenameConversation = async (id: string, title: string) => {
    const updated = await apiRequest<ConversationSummary>(`/api/v1/conversations/${id}`, {
      method: "PATCH",
      body: JSON.stringify({ title }),
    });
    setConversations((prev) => prev.map((c) => (c.id === id ? updated : c)));
  };

  const handleDeleteConversation = async (id: string) => {
    await apiRequest(`/api/v1/conversations/${id}`, { method: "DELETE" });
    setConversations((prev) => prev.filter((c) => c.id !== id));
    if (activeConvId === id) {
      handleNewChat();
    }
  };

  const handleSend = async (overrideText?: string) => {
    const question = (overrideText ?? input).trim();
    if (!question || isSending) return;
    if (question.length > maxQuestionLen) {
      setGlobalError({
        code: "VALIDATION_ERROR",
        message: `Pertanyaan melebihi batas ${maxQuestionLen} karakter.`,
      });
      return;
    }

    setGlobalError(null);
    if (!overrideText) setInput("");

    const tempUserId = `u-${Date.now()}`;
    const tempAssistantId = `a-${Date.now() + 1}`;

    const historyForGuest = !user
      ? messages
          .filter((m) => !m.isStreaming && m.content.trim())
          .slice(-6)
          .map((m) => ({ role: m.role, content: m.content }))
      : [];

    setMessages((prev) => [
      ...prev,
      { id: tempUserId, role: "user", content: question, citations: [] },
      { id: tempAssistantId, role: "assistant", content: "", citations: [], isStreaming: true },
    ]);

    setIsSending(true);
    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await streamChat(
        {
          question,
          conversation_id: user ? activeConvId : null,
          history: historyForGuest,
        },
        {
          onMeta: (meta) => {
            if (user && meta.conversation_id) {
              setActiveConvId(meta.conversation_id);
            }
            setMessages((prev) =>
              prev.map((m) =>
                m.id === tempAssistantId
                  ? {
                      ...m,
                      id: meta.message_id || m.id,
                      rewritten_query: meta.rewritten_query,
                    }
                  : m
              )
            );
          },
          onDelta: (text) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === tempAssistantId || m.isStreaming
                  ? { ...m, content: m.content + text }
                  : m
              )
            );
          },
          onCitations: (citations) => {
            setMessages((prev) =>
              prev.map((m) => (m.isStreaming ? { ...m, citations } : m))
            );
          },
          onDone: (done) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.isStreaming
                  ? {
                      ...m,
                      isStreaming: false,
                      is_out_of_scope: done.is_out_of_scope,
                      out_of_scope_reason: done.out_of_scope_reason,
                      model_version: done.model_version,
                      latency_ms: done.latency_ms,
                      max_similarity: done.max_similarity,
                    }
                  : m
              )
            );
            if (user) {
              loadConversations(convSearch);
            }
          },
          onError: (err) => {
            setGlobalError(err);
            setMessages((prev) =>
              prev.map((m) =>
                m.isStreaming
                  ? {
                      ...m,
                      isStreaming: false,
                      errorMessage: err.message,
                      content: m.content || "",
                    }
                  : m
              )
            );
          },
        },
        controller.signal
      );
    } catch (err) {
      if ((err as Error).name === "AbortError") {
        setMessages((prev) => prev.filter((m) => !m.isStreaming));
      } else {
        const apiErr =
          err instanceof ApiClientError
            ? { code: apiErrCode(err.code), message: err.message }
            : {
                code: "NETWORK_ERROR",
                message: "Tidak dapat terhubung ke server JuruIF. Periksa koneksi lalu coba lagi.",
              };
        setGlobalError(apiErr);
        setMessages((prev) =>
          prev.map((m) =>
            m.isStreaming
              ? { ...m, isStreaming: false, errorMessage: apiErr.message }
              : m
          )
        );
      }
    } finally {
      setIsSending(false);
      abortRef.current = null;
    }
  };

  const apiErrCode = (code: string) => code || "ERROR";

  const handleComposerKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  const handleLogout = async () => {
    await logout();
    handleNewChat();
  };

  return (
    <div className="flex flex-col h-screen bg-[var(--bg-main)] text-[var(--text-primary)] overflow-hidden">
      {/* Top Header */}
      <header className="h-14 shrink-0 flex items-center justify-between gap-2 px-3 md:px-4 border-b border-[var(--border-default)] bg-[var(--bg-surface)]">
        <div className="flex items-center gap-2 min-w-0">
          {user && (
            <button
              type="button"
              onClick={() => setMobileSidebarOpen(true)}
              aria-label="Buka riwayat percakapan"
              className="md:hidden p-1.5 rounded-lg text-[var(--text-primary)] hover:bg-[var(--bg-user-bubble)] cursor-pointer"
            >
              <Menu className="w-5 h-5" />
            </button>
          )}
          <Link href="/" className="flex items-center gap-2 shrink-0">
            <span className="inline-flex items-center justify-center w-7 h-7 rounded-lg bg-[var(--accent-primary)] text-[var(--text-on-accent)] shrink-0">
              <BookOpen className="w-4 h-4" aria-hidden="true" />
            </span>
            <span className="font-semibold text-base tracking-tight whitespace-nowrap">JuruIF</span>
          </Link>
          {!authLoading && (
            <Badge variant={user ? "neutral" : "info"} className="hidden sm:inline-flex">
              {user ? (user.role === "admin" ? "Admin" : "Mahasiswa") : "Mode Tamu"}
            </Badge>
          )}
        </div>

        <div className="flex items-center gap-2 shrink-0">
          {!user && (
            <Button variant="primary" size="sm" onClick={handleNewChat}>
              <Plus className="w-3.5 h-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">Percakapan Baru</span>
            </Button>
          )}

          <ThemeToggle />

          {user?.role === "admin" && (
            <Link
              href="/admin"
              className="inline-flex items-center gap-1.5 h-8 px-2.5 rounded-lg border border-[var(--border-input)] bg-[var(--bg-surface)] text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-user-bubble)] transition-colors"
            >
              <ShieldCheck className="w-3.5 h-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">Admin</span>
            </Link>
          )}

          {!authLoading &&
            (user ? (
              <div className="flex items-center gap-2">
                <span className="hidden lg:inline text-xs text-[var(--text-secondary)] max-w-[140px] truncate">
                  {user.full_name}
                </span>
                <Button variant="secondary" size="sm" onClick={handleLogout} aria-label="Keluar">
                  <LogOut className="w-3.5 h-3.5" aria-hidden="true" />
                  <span className="hidden sm:inline">Keluar</span>
                </Button>
              </div>
            ) : (
              <Link
                href="/login"
                className="inline-flex items-center gap-1.5 h-8 px-3 rounded-lg border border-[var(--border-input)] bg-[var(--bg-surface)] text-xs font-medium text-[var(--text-primary)] hover:bg-[var(--bg-user-bubble)] transition-colors"
              >
                <LogIn className="w-3.5 h-3.5" aria-hidden="true" />
                Masuk
              </Link>
            ))}
        </div>
      </header>

      {/* Main Layout */}
      <div className="flex flex-1 min-h-0 overflow-hidden">
        {user && (
          <HistorySidebar
            openMobile={mobileSidebarOpen}
            onCloseMobile={() => setMobileSidebarOpen(false)}
            conversations={conversations}
            loading={convsLoading}
            activeId={activeConvId}
            search={convSearch}
            onSearchChange={setConvSearch}
            onNewChat={handleNewChat}
            onSelectConversation={handleSelectConversation}
            onRenameConversation={handleRenameConversation}
            onDeleteConversation={handleDeleteConversation}
          />
        )}

        {/* Center Chat Column */}
        <main className="flex-1 flex flex-col min-w-0 h-full overflow-hidden">
          <div className="flex-1 overflow-y-auto px-3 sm:px-6 py-4">
            <div className="max-w-3xl mx-auto space-y-4">
              {/* Guest banner */}
              {!authLoading && !user && (
                <AlertBanner
                  variant="info"
                  title="Anda menggunakan Mode Tamu"
                  action={
                    <Link
                      href="/login"
                      className="inline-flex items-center h-7 px-2.5 rounded-lg bg-[var(--accent-primary)] text-[var(--text-on-accent)] text-xs font-semibold hover:brightness-95"
                    >
                      Masuk
                    </Link>
                  }
                >
                  Riwayat percakapan tidak disimpan di server dan batas permintaan lebih ketat.
                  Masuk dengan akun mahasiswa untuk menyimpan riwayat percakapan Anda.
                </AlertBanner>
              )}

              {/* Honest empty state when no active indexed PDFs exist */}
              {health && health.active_documents === 0 && (
                <AlertBanner variant="warning" title="Belum ada dokumen akademik terindeks">
                  Saat ini belum ada dokumen pedoman akademik aktif di basis pengetahuan.
                  Administrator perlu mengunggah dan memproses dokumen PDF terlebih dahulu.
                </AlertBanner>
              )}

              {globalError && (
                <AlertBanner
                  variant={globalError.code === "RATE_LIMITED" ? "warning" : "danger"}
                  title={
                    globalError.code === "RATE_LIMITED"
                      ? "Batas Permintaan Tercapai"
                      : "Terjadi Kesalahan"
                  }
                  onDismiss={() => setGlobalError(null)}
                >
                  {globalError.message}
                </AlertBanner>
              )}

              {/* Conversation loading skeleton */}
              {loadingConvDetail ? (
                <div className="space-y-4 pt-4">
                  <Skeleton className="h-14 w-2/3 ml-auto" />
                  <Skeleton className="h-28 w-5/6" />
                </div>
              ) : messages.length === 0 ? (
                /* Welcome state */
                <section className="pt-8 md:pt-14 pb-6 space-y-6">
                  <div className="space-y-2">
                    <h1 className="text-xl md:text-2xl font-semibold tracking-tight text-[var(--text-primary)]">
                      Tanya Pedoman Akademik Teknik Informatika
                    </h1>
                    <p className="text-sm text-[var(--text-secondary)] leading-relaxed max-w-2xl">
                      Ajukan pertanyaan terkait peraturan dan petunjuk teknis akademik. Jawaban
                      disusun langsung dari potongan dokumen resmi yang terindeks beserta rujukan
                      halamannya.
                    </p>
                  </div>

                  {/* Admin-managed starter prompts — strictly hidden if empty */}
                  {starterPrompts.length > 0 && (
                    <div className="space-y-2">
                      <p className="text-xs font-medium text-[var(--text-secondary)]">
                        Contoh Pertanyaan
                      </p>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                        {starterPrompts.map((prompt) => (
                          <button
                            key={prompt.id}
                            type="button"
                            onClick={() => handleSend(prompt.prompt_text)}
                            disabled={isSending}
                            className="text-left p-3 rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] hover:bg-[var(--accent-muted)] hover:border-[var(--accent-primary)] transition-colors cursor-pointer disabled:opacity-50"
                          >
                            <p className="text-xs font-semibold text-[var(--text-primary)]">
                              {prompt.label}
                            </p>
                            <p className="text-xs text-[var(--text-secondary)] mt-1 line-clamp-2">
                              {prompt.prompt_text}
                            </p>
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                </section>
              ) : (
                /* Message thread */
                <div className="space-y-4 pb-2" role="log" aria-live="polite">
                  {messages.map((msg) => {
                    const isUser = msg.role === "user";
                    return (
                      <div
                        key={msg.id}
                        className={`flex ${isUser ? "justify-end" : "justify-start"}`}
                      >
                        <article
                          className={`rounded-xl px-4 py-3 border ${
                            isUser
                              ? "max-w-[88%] sm:max-w-[78%] bg-[var(--bg-user-bubble)] border-[var(--border-default)]"
                              : "w-full bg-[var(--bg-surface)] border-[var(--border-default)]"
                          }`}
                        >
                          {!isUser && (
                            <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                              <span className="text-xs font-semibold text-[var(--text-primary)]">
                                JuruIF
                              </span>
                              <div className="flex flex-wrap items-center gap-1.5">
                                {msg.is_out_of_scope && !msg.isStreaming && (
                                  <Badge variant="warning">Di luar cakupan dokumen</Badge>
                                )}
                                {msg.latency_ms != null && !msg.isStreaming && (
                                  <span className="text-[11px] font-mono text-[var(--text-secondary)]">
                                    {msg.latency_ms} ms
                                  </span>
                                )}
                              </div>
                            </div>
                          )}

                          {msg.errorMessage ? (
                            <p className="text-sm text-[var(--semantic-danger)]">
                              {msg.errorMessage}
                            </p>
                          ) : msg.isStreaming && !msg.content ? (
                            <div className="space-y-2 py-1">
                              <p className="text-xs text-[var(--text-secondary)]">
                                Menelusuri dokumen akademik...
                              </p>
                              <Skeleton className="h-3.5 w-3/4" />
                              <Skeleton className="h-3.5 w-1/2" />
                            </div>
                          ) : isUser ? (
                            <p className="text-sm md:text-[15px] leading-relaxed whitespace-pre-wrap text-[var(--text-primary)]">
                              {msg.content}
                            </p>
                          ) : (
                            <SafeMarkdown content={msg.content} />
                          )}

                          {/* Validated source citations chips (only after streaming finishes) */}
                          {!isUser && !msg.isStreaming && msg.citations.length > 0 && (
                            <div className="mt-3 pt-2.5 border-t border-[var(--border-default)] space-y-1.5">
                              <p className="text-xs font-medium text-[var(--text-secondary)]">
                                Sumber Rujukan ({msg.citations.length})
                              </p>
                              <div className="flex flex-wrap gap-1.5">
                                {msg.citations.map((cit, idx) => {
                                  const active =
                                    selectedCitation?.chunk_code === cit.chunk_code;
                                  const pages =
                                    cit.page_start === cit.page_end
                                      ? `Hal. ${cit.page_start}`
                                      : `Hal. ${cit.page_start}–${cit.page_end}`;
                                  return (
                                    <button
                                      key={`${cit.chunk_code}-${idx}`}
                                      type="button"
                                      onClick={() => {
                                        setSelectedCitation(cit);
                                        setSelectedCitationGroup(msg.citations);
                                      }}
                                      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-xs transition-colors cursor-pointer ${
                                        active
                                          ? "bg-[var(--accent-muted)] border-[var(--accent-primary)] text-[var(--text-primary)] font-medium"
                                          : "bg-[var(--bg-main)] border-[var(--border-default)] text-[var(--text-primary)] hover:bg-[var(--accent-muted)] hover:border-[var(--accent-primary)]"
                                      }`}
                                    >
                                      <FileText
                                        className="w-3.5 h-3.5 shrink-0 text-[var(--text-secondary)]"
                                        aria-hidden="true"
                                      />
                                      <span className="truncate max-w-[200px]">
                                        {cit.document_title}
                                      </span>
                                      <span className="font-mono text-[11px] text-[var(--text-secondary)] shrink-0">
                                        · {pages}
                                      </span>
                                    </button>
                                  );
                                })}
                              </div>
                            </div>
                          )}
                        </article>
                      </div>
                    );
                  })}
                  <div ref={bottomRef} />
                </div>
              )}
            </div>
          </div>

          {/* Sticky Composer */}
          <div className="shrink-0 border-t border-[var(--border-default)] bg-[var(--bg-surface)] px-3 sm:px-6 py-3">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                handleSend();
              }}
              className="max-w-3xl mx-auto space-y-2"
            >
              <div className="flex items-end gap-2">
                <div className="flex-1 min-w-0">
                  <label htmlFor="chat-composer" className="sr-only">
                    Tulis pertanyaan akademik Anda
                  </label>
                  <textarea
                    id="chat-composer"
                    ref={textareaRef}
                    rows={2}
                    value={input}
                    onChange={(e) => setInput(e.target.value)}
                    onKeyDown={handleComposerKeyDown}
                    maxLength={maxQuestionLen}
                    placeholder="Tulis pertanyaan seputar pedoman akademik..."
                    disabled={isSending}
                    className="w-full rounded-lg border border-[var(--border-input)] bg-[var(--bg-main)] px-3 py-2 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-secondary)] resize-none shadow-sm"
                  />
                </div>
                <Button
                  type="submit"
                  variant="primary"
                  size="md"
                  isLoading={isSending}
                  disabled={!input.trim() || isSending}
                  className="shrink-0 h-10"
                >
                  {!isSending && <Send className="w-4 h-4" aria-hidden="true" />}
                  Kirim
                </Button>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--text-secondary)]">
                <p>
                  Jawaban berasal dari dokumen terindeks dan tetap perlu diverifikasi ke dokumen
                  resmi program studi.
                </p>
                <span className="font-mono shrink-0">
                  {input.length}/{maxQuestionLen}
                </span>
              </div>
            </form>
          </div>
        </main>

        {/* Reference Side Panel / Mobile Drawer */}
        <CitationPanel
          citation={selectedCitation}
          allCitations={selectedCitationGroup}
          onSelect={setSelectedCitation}
          onClose={() => {
            setSelectedCitation(null);
            setSelectedCitationGroup([]);
          }}
        />
      </div>
    </div>
  );
}
