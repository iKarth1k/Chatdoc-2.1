"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { chatdocApi } from "@/services/chatdocApi";
import type { HealthResponse } from "@/types/api";

export function useSystemHealth(pollIntervalMs = 0) {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);
  const inFlightRef = useRef(false);

  const refresh = useCallback(async (manual = false) => {
    if (inFlightRef.current) return;
    inFlightRef.current = true;
    const startedAt = Date.now();
    if (manual) {
      setRefreshing(true);
    }
    try {
      setError(null);
      const data = await chatdocApi.getHealth();
      setHealth(data);
      setLastUpdated(new Date());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load system status.");
    } finally {
      if (manual) {
        // Ensure a brief visible spin even when local FastAPI replies in <10 ms.
        const remaining = 350 - (Date.now() - startedAt);
        if (remaining > 0) {
          await new Promise((resolve) => window.setTimeout(resolve, remaining));
        }
        setRefreshing(false);
      }
      setLoading(false);
      inFlightRef.current = false;
    }
  }, []);

  useEffect(() => {
    void refresh(false);
    if (!pollIntervalMs) return;
    const timer = window.setInterval(() => void refresh(false), pollIntervalMs);
    return () => window.clearInterval(timer);
  }, [refresh, pollIntervalMs]);

  return { health, loading, refreshing, error, lastUpdated, refresh };
}
