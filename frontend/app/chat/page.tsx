"use client";

import {
  AlertTriangle,
  ArrowUp,
  Loader2,
  RotateCcw,
  ShieldAlert,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { RetrievedContextDrawer } from "@/components/RetrievedContextDrawer";
import { SourcesAccordion } from "@/components/SourcesAccordion";
import { useChatSession } from "@/hooks/useChatSession";
import { formatCurrency } from "@/services/apiClient";
import type { ChatMessage } from "@/types/api";

const SUGGESTED_QUESTIONS = [
  "What is the monthly price of the Enterprise package?",
  "How many business days does client onboarding take?",
  "What is the cancellation notice period in our policy?",
  "Does the company offer blockchain mining hardware in Antarctica?",
];

export default function ChatPage() {
  const { messages, sending, sendMessage, clearSession } = useChatSession();
  const [input, setInput] = useState("");
  const [activeInspect, setActiveInspect] = useState<{
    message: ChatMessage;
    question: string;
  } | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages.length, sending]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!input.trim() || sending) return;
    const q = input;
    setInput("");
    await sendMessage(q);
  };

  const findPrecedingQuestion = (idx: number): string => {
    for (let i = idx - 1; i >= 0; i--) {
      if (messages[i].role === "user") return messages[i].content;
    }
    return "";
  };

  return (
    <div className="flex h-[calc(100vh-7rem)] min-h-[520px] flex-col gap-4 lg:h-[calc(100vh-3.5rem)]">
      {/* Page Header */}
      <header className="flex shrink-0 flex-wrap items-end justify-between gap-3 border-b border-zinc-200/80 pb-4">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-zinc-900">
            Chat
          </h1>
          <p className="mt-1 text-[13px] text-zinc-500">
            Ask questions grounded in indexed documents with verifiable citations and conflict alerts.
          </p>
        </div>
        {messages.length > 0 && (
          <button
            type="button"
            onClick={clearSession}
            className="inline-flex h-8 items-center gap-1.5 rounded-md border border-zinc-300 bg-white px-3 text-xs font-medium text-zinc-700 transition-colors hover:bg-zinc-50"
          >
            <RotateCcw className="h-3.5 w-3.5 text-zinc-500" strokeWidth={1.75} />
            <span>New conversation</span>
          </button>
        )}
      </header>

      {/* Conversation Transcript */}
      <div className="flex-1 overflow-y-auto rounded-lg border border-zinc-200 bg-white">
        {messages.length === 0 ? (
          <div className="mx-auto flex h-full max-w-2xl flex-col items-center justify-center px-5 py-12 text-center">
            <div className="flex h-10 w-10 items-center justify-center rounded-md border border-zinc-200 bg-zinc-50 font-mono text-xs font-semibold text-[#1b365d]">
              CD
            </div>
            <h2 className="mt-4 text-[16px] font-semibold tracking-tight text-zinc-900">
              Ask about your documents
            </h2>
            <p className="mt-1.5 max-w-md text-[13px] leading-relaxed text-zinc-500">
              Responses are synthesized strictly from retrieved source passages, include inline citations, and decline when supporting evidence is insufficient.
            </p>
            <div className="mt-7 grid w-full grid-cols-1 gap-2 sm:grid-cols-2">
              {SUGGESTED_QUESTIONS.map((q) => (
                <button
                  key={q}
                  type="button"
                  onClick={() => void sendMessage(q)}
                  className="rounded-lg border border-zinc-200 bg-zinc-50/70 px-3.5 py-3 text-left text-[12.5px] leading-snug text-zinc-700 transition-colors hover:border-[#cbd5e1] hover:bg-[#eef2f7]/60 hover:text-[#1b365d]"
                >
                  {q}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="mx-auto max-w-3xl space-y-7 px-4 py-6 sm:px-6 sm:py-8">
            {messages.map((msg, idx) =>
              msg.role === "user" ? (
                <div key={msg.id} className="flex justify-end">
                  <div className="max-w-[85%] rounded-lg rounded-br-sm bg-[#1b365d] px-4 py-2.5 text-[13.5px] leading-relaxed text-white sm:max-w-[75%]">
                    {msg.content}
                  </div>
                </div>
              ) : (
                <article key={msg.id} className="space-y-3">
                  {/* Label Row */}
                  <div className="flex items-center gap-2">
                    <span className="flex h-6 w-6 items-center justify-center rounded border border-zinc-200 bg-zinc-50 font-mono text-[10px] font-semibold text-[#1b365d]">
                      CD
                    </span>
                    <span className="text-xs font-semibold text-zinc-900">
                      ChatDoc 2.1
                    </span>
                    {msg.meta && (
                      <span className="font-mono text-[11px] tabular-nums text-zinc-400">
                        {msg.meta.latency_ms} ms
                      </span>
                    )}
                  </div>

                  {/* Conflict Alert Banner */}
                  {msg.meta && msg.meta.conflicts.length > 0 && (
                    <div className="rounded-lg border border-amber-200 bg-amber-50/70 px-4 py-3 text-xs text-amber-950">
                      <p className="flex items-center gap-1.5 font-semibold text-amber-900">
                        <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-600" />
                        <span>
                          Pricing conflict detected ({msg.meta.conflicts.length})
                        </span>
                      </p>
                      <ul className="mt-2 space-y-1.5 text-[12px] leading-relaxed">
                        {msg.meta.conflicts.map((c) => (
                          <li key={c.conflict_id}>
                            <span className="font-semibold">{c.item_label}:</span>{" "}
                            <span className="font-mono tabular-nums">
                              {formatCurrency(c.previous_amount, c.currency)}
                            </span>{" "}
                            <span className="text-amber-800/80">
                              ({c.previous_document_name})
                            </span>{" "}
                            vs{" "}
                            <span className="font-mono tabular-nums">
                              {formatCurrency(c.new_amount, c.currency)}
                            </span>{" "}
                            <span className="text-amber-800/80">
                              ({c.new_document_name})
                            </span>{" "}
                            —{" "}
                            {c.status === "resolved" &&
                            c.authoritative_amount !== null ? (
                              <span className="font-semibold text-emerald-800">
                                Selected{" "}
                                <span className="font-mono tabular-nums">
                                  {formatCurrency(
                                    c.authoritative_amount,
                                    c.currency
                                  )}
                                </span>{" "}
                                ({c.authoritative_document_name})
                              </span>
                            ) : (
                              <span className="font-semibold text-amber-900">
                                Human review required
                              </span>
                            )}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {/* Answer Body */}
                  <div
                    className={`rounded-lg border px-4 py-3.5 text-[14px] leading-[1.65] ${
                      msg.error
                        ? "border-rose-200 bg-rose-50/70 text-rose-900"
                        : msg.meta?.refused
                        ? "border-amber-200 bg-amber-50/60 text-amber-950"
                        : "border-zinc-200/90 bg-zinc-50/50 text-zinc-800"
                    }`}
                  >
                    {msg.meta?.refused && (
                      <div className="mb-2 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.04em] text-amber-800">
                        <ShieldAlert className="h-3.5 w-3.5 shrink-0" />
                        <span>Grounded refusal</span>
                      </div>
                    )}
                    <p className="whitespace-pre-wrap">{msg.content}</p>
                    {msg.error && (
                      <p className="mt-1.5 text-xs text-rose-700">{msg.error}</p>
                    )}
                  </div>

                  {/* Collapsible Sources */}
                  {msg.meta && msg.meta.citations.length > 0 && (
                    <SourcesAccordion
                      citations={msg.meta.citations}
                      onSelectSource={() =>
                        setActiveInspect({
                          message: msg,
                          question: findPrecedingQuestion(idx),
                        })
                      }
                    />
                  )}
                </article>
              )
            )}

            {sending && (
              <div className="space-y-2.5" aria-live="polite">
                <div className="flex items-center gap-2">
                  <span className="flex h-6 w-6 items-center justify-center rounded border border-zinc-200 bg-zinc-50 font-mono text-[10px] font-semibold text-[#1b365d]">
                    CD
                  </span>
                  <span className="text-xs font-semibold text-zinc-900">
                    ChatDoc 2.1
                  </span>
                </div>
                <div className="inline-flex items-center gap-2.5 rounded-lg border border-zinc-200 bg-zinc-50/70 px-4 py-3 text-[13px] text-zinc-600">
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-[#1b365d]" />
                  <span>Retrieving sources and generating answer…</span>
                </div>
              </div>
            )}

            <div ref={bottomRef} />
          </div>
        )}
      </div>

      {/* Composer */}
      <form
        onSubmit={handleSubmit}
        className="flex shrink-0 items-center gap-2 rounded-lg border border-zinc-300 bg-white p-2 transition-colors focus-within:border-[#1b365d] focus-within:ring-2 focus-within:ring-[#1b365d]/10"
      >
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask a question about your uploaded documents…"
          className="min-w-0 flex-1 bg-transparent px-2.5 py-1.5 text-[13.5px] text-zinc-900 placeholder:text-zinc-400 focus:outline-none"
          disabled={sending}
          aria-label="Question"
        />
        <button
          type="submit"
          disabled={sending || !input.trim()}
          className="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-md bg-[#1b365d] px-3.5 text-[13px] font-medium text-white transition-colors hover:bg-[#142947] disabled:cursor-not-allowed disabled:opacity-40"
          aria-label="Send question"
        >
          {sending ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <ArrowUp className="h-3.5 w-3.5" strokeWidth={2} />
          )}
          <span className="hidden sm:inline">Send</span>
        </button>
      </form>

      {activeInspect?.message.meta && (
        <RetrievedContextDrawer
          open={true}
          onClose={() => setActiveInspect(null)}
          requestId={activeInspect.message.meta.request_id}
          question={activeInspect.question}
          refused={activeInspect.message.meta.refused}
          refusalReason={activeInspect.message.meta.refusal_reason}
          topScore={activeInspect.message.meta.top_score}
          lexicalOverlap={activeInspect.message.meta.lexical_overlap}
          passages={activeInspect.message.meta.retrieved_chunks}
        />
      )}
    </div>
  );
}
