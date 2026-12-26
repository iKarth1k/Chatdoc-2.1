"use client";

import { useCallback, useState } from "react";
import { ApiClientError } from "@/services/apiClient";
import { chatdocApi } from "@/services/chatdocApi";
import type { ChatMessage } from "@/types/api";

export function useChatSession() {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [sending, setSending] = useState(false);

  const sendMessage = useCallback(async (question: string) => {
    const trimmed = question.trim();
    if (!trimmed) return;

    const userMsg: ChatMessage = {
      id: `u-${Date.now()}`,
      role: "user",
      content: trimmed,
      createdAt: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, userMsg]);
    setSending(true);

    try {
      const response = await chatdocApi.askQuestion(trimmed);
      const assistantMsg: ChatMessage = {
        id: response.request_id,
        role: "assistant",
        content: response.answer,
        createdAt: new Date().toISOString(),
        meta: response,
      };
      setMessages((prev) => [...prev, assistantMsg]);
    } catch (err) {
      const isRateLimited = err instanceof ApiClientError && err.status === 429;
      const isTooLarge = err instanceof ApiClientError && err.status === 413;
      const assistantError: ChatMessage = {
        id: `e-${Date.now()}`,
        role: "assistant",
        content: isRateLimited
          ? "Rate limit reached. Please slow down and try again shortly."
          : isTooLarge
          ? "Your request is too large to process."
          : "Unable to process your question right now.",
        createdAt: new Date().toISOString(),
        error: err instanceof Error ? err.message : "Unknown backend error.",
      };
      setMessages((prev) => [...prev, assistantError]);
    } finally {
      setSending(false);
    }
  }, []);

  const clearSession = useCallback(() => {
    setMessages([]);
  }, []);

  return { messages, sending, sendMessage, clearSession };
}
