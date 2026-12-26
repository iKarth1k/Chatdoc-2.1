/** Shared HTTP client with structured error normalization. */

import type { ApiErrorPayload } from "@/types/api";

const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000"
).replace(/\/+$/, "");

const parsedMaxUploadMb = Number.parseInt(
  process.env.NEXT_PUBLIC_MAX_UPLOAD_SIZE_MB || "20",
  10
);

/** Usability hint matching backend MAX_UPLOAD_SIZE_MB; backend stays authoritative. */
export const MAX_UPLOAD_FILE_SIZE_MB =
  Number.isFinite(parsedMaxUploadMb) && parsedMaxUploadMb > 0
    ? parsedMaxUploadMb
    : 20;

export const MAX_UPLOAD_FILE_SIZE_BYTES = MAX_UPLOAD_FILE_SIZE_MB * 1024 * 1024;

export class ApiClientError extends Error {
  status: number;
  code: string;
  details?: Record<string, unknown>;
  retryAfterSeconds?: number;

  constructor(
    message: string,
    status: number,
    code = "api_error",
    details?: Record<string, unknown>,
    retryAfterSeconds?: number
  ) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.retryAfterSeconds = retryAfterSeconds;
  }
}

function parseRetryAfterSeconds(headerValue: string | null): number | undefined {
  if (!headerValue) return undefined;
  const trimmed = headerValue.trim();
  if (!trimmed) return undefined;

  if (/^\d+$/.test(trimmed)) {
    const seconds = Number.parseInt(trimmed, 10);
    return Number.isFinite(seconds) && seconds > 0 ? seconds : undefined;
  }

  const parsedDate = Date.parse(trimmed);
  if (!Number.isNaN(parsedDate)) {
    const diffSeconds = Math.ceil((parsedDate - Date.now()) / 1000);
    return diffSeconds > 0 ? diffSeconds : undefined;
  }

  return undefined;
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const url = `${API_BASE_URL}${path}`;
  let response: Response;
  try {
    response = await fetch(url, {
      ...options,
      cache: "no-store",
    });
  } catch {
    throw new ApiClientError(
      `Cannot reach backend at ${API_BASE_URL}. Make sure FastAPI is running.`,
      0,
      "network_error"
    );
  }

  if (!response.ok) {
    let payload: ApiErrorPayload | null = null;
    try {
      payload = (await response.json()) as ApiErrorPayload;
    } catch {
      payload = null;
    }
    const err = payload?.error;
    if (response.status === 413) {
      const sizeMessage =
        err?.code === "file_too_large"
          ? err.message
          : err?.details?.category === "upload"
          ? `Upload is too large. Please keep files under ${MAX_UPLOAD_FILE_SIZE_MB} MB.`
          : err?.message || "The request exceeds the maximum permitted size.";

      throw new ApiClientError(
        sizeMessage,
        413,
        err?.code || "request_too_large",
        err?.details
      );
    }

    if (response.status === 429) {
      const detailRetry =
        typeof err?.details?.retry_after_seconds === "number" &&
        Number.isFinite(err.details.retry_after_seconds) &&
        err.details.retry_after_seconds > 0
          ? Math.ceil(err.details.retry_after_seconds)
          : undefined;
      const retryAfterSeconds =
        parseRetryAfterSeconds(response.headers.get("Retry-After")) ?? detailRetry;
      const rateLimitMessage = retryAfterSeconds
        ? `Too many requests. Please wait ${retryAfterSeconds} second${
            retryAfterSeconds === 1 ? "" : "s"
          } before trying again.`
        : err?.message ||
          "Too many requests. Please wait a moment before trying again.";

      throw new ApiClientError(
        rateLimitMessage,
        429,
        err?.code || "rate_limit_exceeded",
        err?.details,
        retryAfterSeconds
      );
    }

    throw new ApiClientError(
      err?.message || `Request failed with HTTP ${response.status}`,
      response.status,
      err?.code || "http_error",
      err?.details
    );
  }

  return (await response.json()) as T;
}

export function formatCurrency(amount: number, currency = "INR"): string {
  const whole = Math.round(amount);
  const formatted =
    Math.abs(amount - whole) < 0.01
      ? whole.toLocaleString("en-IN")
      : amount.toLocaleString("en-IN", { minimumFractionDigits: 2 });
  return currency.toUpperCase() === "INR"
    ? `₹${formatted}`
    : `${currency} ${formatted}`;
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function formatDateTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}
