import { TriangleAlert } from "lucide-react";

import type { Checks } from "./api";
import { Badge } from "./components/ui/badge";
import { readable } from "./readable";

const SKIPPED: Record<string, string> = {
  routing: "Only your Filings were searched: the router was unavailable.",
  grading: "The checking model was unavailable, so the evidence was not checked for gaps.",
  filings: "Your Filings could not be searched again.",
  table: "SEC financial data could not be searched.",
  table_query: "No query over SEC financial data worked.",
  direct: "A stock reply was shown: the model was unavailable.",
  web: "The web could not be searched.",
  verification:
    "The checking model was unavailable, so claims were not checked against their sources. " +
    "Open the citations to check them.",
  rewrite: "The answer could not be rewritten to fix the problems below.",
};

const TALLY = [
  ["verified", "success", "verified"],
  ["calculated", "muted", "calculated"],
  ["unverified", "warning", "unverified"],
  ["web", "web", "from the web"],
] as const;

/** How the Number check went, and what the analyst should not take on trust. */
export function Flags({ figures, unsupported, uncited, skipped }: Checks) {
  const flags = [
    ...figures
      .filter((f) => f.status === "unverified")
      .map((f) => `Unverified figure: ${readable(f.text)}`),
    ...figures
      .filter((f) => f.status === "web")
      .map((f) => `From the web, not verified: ${readable(f.text)}`),
    ...unsupported.map((claim) => `Not supported by the evidence: ${claim}`),
    ...(uncited ? ["The answer cites no evidence."] : []),
    ...skipped.flatMap((name) => SKIPPED[name] ?? []),
  ];
  if (!flags.length && !figures.length) return null;
  return (
    <div className="flex flex-col gap-2">
      {figures.length > 0 && (
        <p className="flex flex-wrap gap-2">
          {TALLY.map(([status, tone, label]) => {
            const count = figures.filter((f) => f.status === status).length;
            return (
              count > 0 && (
                <Badge key={status} variant={tone}>
                  {count} {count === 1 ? "figure" : "figures"} {label}
                </Badge>
              )
            );
          })}
        </p>
      )}
      {flags.length > 0 && (
        <div className="flex gap-2 rounded-lg bg-warning/10 px-3 py-2.5 text-sm">
          <TriangleAlert aria-hidden className="mt-0.5 size-4 shrink-0 text-warning" />
          <ul className="flex min-w-0 flex-col gap-1 break-words" aria-label="Checks">
            {flags.map((flag, i) => (
              <li key={i}>{flag}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
