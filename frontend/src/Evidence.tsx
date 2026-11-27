import { ChevronDown, X } from "lucide-react";

import { type Citation, filingPageUrl } from "./api";
import { Button } from "./components/ui/button";
import { cn } from "./lib/utils";
import { Source } from "./Source";

/** A short name for where a Citation's Evidence comes from. */
export function sourceLabel({ evidence }: Citation) {
  if (evidence.kind === "web") return evidence.location.title;
  if (evidence.kind === "query_row") return "SEC financial data";
  return `${evidence.location.filing_name} p.${evidence.location.page}`;
}

/** Citations that lead to the same page or web address, which one source button can stand for. */
export function bySource(citations: Citation[]) {
  const groups = new Map<string, Citation[]>();
  for (const citation of citations) {
    const { evidence } = citation;
    const place =
      evidence.kind === "web"
        ? evidence.location.url
        : evidence.kind === "query_row"
          ? `row ${citation.marker}` // each row is its own piece of data
          : filingPageUrl(evidence.location.filing_id, evidence.location.page);
    groups.set(place, [...(groups.get(place) ?? []), citation]);
  }
  return [...groups.values()];
}

/** Whether there is room to show a Filing page inside the app; phones download or truncate PDFs. */
const wide = () => window.matchMedia?.("(min-width: 1024px)").matches ?? false;

/**
 * The Evidence behind a Citation, beside the Conversation on wide screens and as a bottom sheet
 * on narrow ones. A `pinned` Citation was chosen by the analyst; otherwise it is only a preview,
 * which narrow screens leave out.
 */
export function EvidencePanel({
  citation,
  pinned,
  onClose,
}: {
  citation?: Citation;
  pinned: boolean;
  onClose: () => void;
}) {
  if (!citation) {
    return (
      <div className="hidden border-l border-border bg-card p-8 text-center text-sm text-muted-foreground lg:block">
        Sources appear here when you open a citation.
      </div>
    );
  }
  const { marker, evidence } = citation;
  const page =
    (evidence.kind === "passage" || evidence.kind === "table_row") && wide()
      ? filingPageUrl(evidence.location.filing_id, evidence.location.page)
      : undefined;
  return (
    <aside
      aria-label={`Evidence ${marker}`}
      className={cn(
        "min-h-0 flex-col gap-3 overflow-y-auto bg-card p-4 text-sm lg:static lg:flex lg:max-h-none lg:rounded-none lg:border-l lg:border-border lg:shadow-none",
        pinned
          ? "fixed inset-x-0 bottom-0 z-10 flex max-h-[80dvh] rounded-t-2xl shadow-[0_-10px_40px_rgb(15_23_42/0.35)]"
          : "hidden",
      )}
    >
      <div className="flex items-start gap-3">
        <span
          aria-hidden
          className="grid size-7 shrink-0 place-items-center rounded-lg bg-primary text-xs font-bold text-primary-foreground"
        >
          {marker}
        </span>
        <div className="min-w-0 flex-1 break-words">
          <Source evidence={evidence} />
        </div>
        <Button variant="ghost" size="icon" aria-label="Close evidence" onClick={onClose}>
          <X aria-hidden />
        </Button>
      </div>
      {page && (
        <iframe
          // A new frame for each page: changing only the fragment would not turn the page.
          key={page}
          title={sourceLabel(citation)}
          src={`${page}&view=FitH&toolbar=0&navpanes=0`}
          // Shaped like a US Letter page, as filings are, so no empty space is left under it.
          className="aspect-[612/792] w-full shrink-0 rounded-lg border border-border"
        />
      )}
      {/* Folded away under the page; open where the text is all there is to see. */}
      <details key={marker} open={!page} className="group shrink-0">
        <summary className="flex w-fit cursor-pointer list-none items-center gap-1.5 rounded-md py-1 text-xs font-bold tracking-wide text-muted-foreground uppercase outline-none focus-visible:ring-2 focus-visible:ring-ring [&::-webkit-details-marker]:hidden">
          Cited evidence
          <ChevronDown aria-hidden className="size-4 transition-transform group-open:rotate-180" />
        </summary>
        <blockquote
          className={cn(
            "mt-2 max-h-48 overflow-y-auto rounded-r-lg border-l-4 px-3 py-2 break-words whitespace-pre-wrap",
            evidence.kind === "web" ? "border-web bg-web/10" : "border-highlight bg-highlight/10",
          )}
        >
          {evidence.kind === "query_row" ? evidence.text.split(" | ").join("\n") : evidence.text}
        </blockquote>
      </details>
    </aside>
  );
}
