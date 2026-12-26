const BADGE_STYLES: Record<string, { wrap: string; dot: string }> = {
  indexed: {
    wrap: "bg-emerald-50/80 text-emerald-800 ring-emerald-200/80",
    dot: "bg-emerald-600",
  },
  ok: {
    wrap: "bg-emerald-50/80 text-emerald-800 ring-emerald-200/80",
    dot: "bg-emerald-600",
  },
  loaded: {
    wrap: "bg-emerald-50/80 text-emerald-800 ring-emerald-200/80",
    dot: "bg-emerald-600",
  },
  resolved: {
    wrap: "bg-emerald-50/80 text-emerald-800 ring-emerald-200/80",
    dot: "bg-emerald-600",
  },
  processing: {
    wrap: "bg-[#eef2f7] text-[#1b365d] ring-[#cbd5e1]",
    dot: "bg-[#1b365d]",
  },
  pending: {
    wrap: "bg-zinc-100 text-zinc-700 ring-zinc-200",
    dot: "bg-zinc-400",
  },
  standby: {
    wrap: "bg-zinc-100 text-zinc-600 ring-zinc-200",
    dot: "bg-zinc-400",
  },
  superseded: {
    wrap: "bg-amber-50/80 text-amber-800 ring-amber-200/80",
    dot: "bg-amber-500",
  },
  needs_review: {
    wrap: "bg-amber-50/80 text-amber-800 ring-amber-200/80",
    dot: "bg-amber-600",
  },
  refused: {
    wrap: "bg-amber-50/80 text-amber-800 ring-amber-200/80",
    dot: "bg-amber-600",
  },
  degraded: {
    wrap: "bg-amber-50/80 text-amber-800 ring-amber-200/80",
    dot: "bg-amber-600",
  },
  failed: {
    wrap: "bg-rose-50/80 text-rose-800 ring-rose-200/80",
    dot: "bg-rose-600",
  },
  error: {
    wrap: "bg-rose-50/80 text-rose-800 ring-rose-200/80",
    dot: "bg-rose-600",
  },
};

const LABELS: Record<string, string> = {
  needs_review: "Needs review",
  standby: "Standby",
  ok: "Healthy",
};

export function StatusBadge({
  status,
  label,
}: {
  status: string;
  label?: string;
}) {
  const key = status.toLowerCase();
  const style = BADGE_STYLES[key] || {
    wrap: "bg-zinc-100 text-zinc-700 ring-zinc-200",
    dot: "bg-zinc-400",
  };
  const text = label || LABELS[key] || key.replace(/_/g, " ");
  return (
    <span
      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-md px-2 py-0.5 text-[11px] font-medium capitalize ring-1 ring-inset ${style.wrap}`}
    >
      <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${style.dot}`} aria-hidden="true" />
      <span>{text}</span>
    </span>
  );
}
