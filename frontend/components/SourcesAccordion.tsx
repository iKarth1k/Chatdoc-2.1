"use client";

import { ChevronDown, FileText } from "lucide-react";
import { useId, useState } from "react";
import type { Citation } from "@/types/api";

interface SourcesAccordionProps {
  citations: Citation[];
  onSelectSource: () => void;
}

export function SourcesAccordion({
  citations,
  onSelectSource,
}: SourcesAccordionProps) {
  const [expanded, setExpanded] = useState(false);
  const panelId = useId();

  if (citations.length === 0) return null;

  return (
    <div className="space-y-1.5">
      <button
        type="button"
        onClick={() => setExpanded((prev) => !prev)}
        aria-expanded={expanded}
        aria-controls={panelId}
        className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-[11.5px] font-medium transition-colors ${
          expanded
            ? "border-[#cbd5e1] bg-[#eef2f7]/70 text-[#1b365d]"
            : "border-zinc-200 bg-white text-zinc-700 hover:border-zinc-300 hover:bg-zinc-50 hover:text-zinc-900"
        }`}
      >
        <FileText
          className={`h-3 w-3 shrink-0 ${
            expanded ? "text-[#1b365d]" : "text-zinc-400"
          }`}
          strokeWidth={1.75}
        />
        <span>
          Sources{" "}
          <span className="font-mono text-[10.5px] tabular-nums text-zinc-500">
            ({citations.length})
          </span>
        </span>
        <ChevronDown
          className={`h-3.5 w-3.5 shrink-0 text-zinc-400 transition-transform duration-200 ${
            expanded ? "rotate-180 text-[#1b365d]" : ""
          }`}
          strokeWidth={1.75}
          aria-hidden="true"
        />
      </button>

      {/* Smooth CSS grid-row collapse/expand without clipping long paths */}
      <div
        id={panelId}
        className={`grid transition-all duration-200 ease-out ${
          expanded
            ? "grid-rows-[1fr] opacity-100"
            : "grid-rows-[0fr] opacity-0 pointer-events-none"
        }`}
        aria-hidden={!expanded}
      >
        <div className="overflow-hidden">
          <div className="mt-1 divide-y divide-zinc-100 overflow-hidden rounded-lg border border-zinc-200 bg-white">
            {citations.map((cit, cIdx) => (
              <button
                key={`${cit.document_id}-${cit.section}-${cit.page_number ?? "na"}-${cIdx}`}
                type="button"
                onClick={onSelectSource}
                tabIndex={expanded ? 0 : -1}
                className="block w-full px-3.5 py-2.5 text-left transition-colors hover:bg-zinc-50/80"
                title="Open full retrieved context"
              >
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="flex min-w-0 flex-1 items-start gap-2">
                    <span className="mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded bg-zinc-100 font-mono text-[10px] font-medium tabular-nums text-zinc-600">
                      {cIdx + 1}
                    </span>
                    <div className="min-w-0 flex-1">
                      <p className="break-words text-[12px] font-medium leading-snug text-zinc-900">
                        {cit.document_name}
                      </p>
                      <div className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px] text-zinc-500">
                        <span className="break-words">{cit.section}</span>
                        {cit.page_number !== null && (
                          <>
                            <span className="text-zinc-300">·</span>
                            <span className="shrink-0 font-mono tabular-nums text-zinc-600">
                              Page {cit.page_number}
                            </span>
                          </>
                        )}
                        <span className="text-zinc-300">·</span>
                        <span className="shrink-0 font-mono tabular-nums text-zinc-500">
                          v{cit.version_label}
                        </span>
                      </div>
                      {cit.excerpt && (
                        <p className="mt-1.5 line-clamp-2 break-words text-[11px] leading-relaxed text-zinc-500">
                          {cit.excerpt}
                        </p>
                      )}
                    </div>
                  </div>
                  <span className="shrink-0 rounded bg-zinc-100 px-1.5 py-0.5 font-mono text-[10.5px] font-medium tabular-nums text-zinc-600">
                    {cit.score.toFixed(3)}
                  </span>
                </div>
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
