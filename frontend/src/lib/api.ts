import type { Citation } from "./types";

const API_BASE = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/+$/, "");

let inMemoryCsrfToken: string | null = null;

export function setCsrfToken(token: string | null) {
  inMemoryCsrfToken = token;
}

export function getCsrfToken(): string | null {
  if (inMemoryCsrfToken) return inMemoryCsrfToken;
  if (typeof document === "undefined") return null;
  const match = document.cookie
    .split("; ")
    .find((row) => row.startsWith("juruif_csrf_token="));
  return match ? decodeURIComponent(match.split("=")[1] || "") : null;
}

export class ApiClientError extends Error {
  status: number;
  code: string;
  details?: Record<string, unknown>;

  constructor(status: number, code: string, message: string, details?: Record<string, unknown>) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const method = (options.method || "GET").toUpperCase();
  const headers = new Headers(options.headers || {});

  const isFormData = typeof FormData !== "undefined" && options.body instanceof FormData;
  if (!isFormData && options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
    const csrf = getCsrfToken();
    if (csrf) {
      headers.set("X-CSRF-Token", csrf);
    }
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    method,
    headers,
    credentials: "include",
  });

  if (!response.ok) {
    let code = "HTTP_ERROR";
    let message = `Permintaan gagal (${response.status}).`;
    let details: Record<string, unknown> | undefined;
    try {
      const payload = await response.json();
      if (payload?.error) {
        code = payload.error.code || code;
        message = payload.error.message || message;
        details = payload.error.details;
      }
    } catch {
      // keep default message
    }
    throw new ApiClientError(response.status, code, message, details);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export interface StreamHandlers {
  onMeta?: (data: {
    conversation_id: string | null;
    conversation_title?: string | null;
    message_id: string | null;
    rewritten_query: string | null;
  }) => void;
  onDelta?: (text: string) => void;
  onCitations?: (citations: Citation[]) => void;
  onDone?: (data: {
    is_out_of_scope: boolean;
    out_of_scope_reason: string | null;
    model_version: string | null;
    latency_ms: number;
    max_similarity: number | null;
  }) => void;
  onError?: (err: { code: string; message: string }) => void;
}

export async function streamChat(
  payload: {
    question: string;
    conversation_id?: string | null;
    history?: Array<{ role: "user" | "assistant"; content: string }>;
  },
  handlers: StreamHandlers,
  signal?: AbortSignal
): Promise<void> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    Accept: "text/event-stream",
  };
  const csrf = getCsrfToken();
  if (csrf) {
    headers["X-CSRF-Token"] = csrf;
  }

  const response = await fetch(`${API_BASE}/api/v1/chat/stream`, {
    method: "POST",
    headers,
    credentials: "include",
    body: JSON.stringify(payload),
    signal,
  });

  if (!response.ok) {
    let code = "HTTP_ERROR";
    let message = `Permintaan gagal (${response.status}).`;
    try {
      const errBody = await response.json();
      if (errBody?.error) {
        code = errBody.error.code || code;
        message = errBody.error.message || message;
      }
    } catch {
      // ignore
    }
    throw new ApiClientError(response.status, code, message);
  }

  if (!response.body) {
    throw new ApiClientError(500, "STREAM_ERROR", "Stream respons tidak tersedia.");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  const processBlock = (rawBlock: string) => {
    const lines = rawBlock.split(/\r?\n/);
    let eventName = "";
    const dataLines: string[] = [];
    for (const line of lines) {
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trim());
      }
    }
    if (!eventName || dataLines.length === 0) return;
    const dataStr = dataLines.join("\n");
    try {
      const parsed = JSON.parse(dataStr);
      if (eventName === "meta") handlers.onMeta?.(parsed);
      else if (eventName === "delta") handlers.onDelta?.(parsed.text || "");
      else if (eventName === "citations") handlers.onCitations?.(parsed.citations || []);
      else if (eventName === "done") handlers.onDone?.(parsed);
      else if (eventName === "error") handlers.onError?.(parsed);
    } catch {
      // ignore malformed chunk
    }
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split(/\r?\n\r?\n/);
    buffer = parts.pop() || "";
    for (const part of parts) {
      if (part.trim()) processBlock(part);
    }
  }
  if (buffer.trim()) {
    processBlock(buffer);
  }
}
