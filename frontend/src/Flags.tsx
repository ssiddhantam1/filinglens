import type { Checks } from "./api";

const SKIPPED: Record<string, string> = {
  routing: "Only your Filings were searched: the router was unavailable.",
  grading: "The evidence was not checked for gaps.",
  filings: "Your Filings could not be searched again.",
  table: "SEC financial data could not be searched.",
  table_query: "No query over SEC financial data worked.",
  direct: "A stock reply was shown: the model was unavailable.",
  web: "The web could not be searched.",
  verification: "Claims were not checked against their sources.",
  rewrite: "The answer could not be rewritten to fix the problems below.",
};

/** What the analyst should not take on trust. */
export function Flags({ figures, unsupported, uncited, skipped }: Checks) {
  const flags = [
    ...figures.filter((f) => f.status === "unverified").map((f) => `Unverified figure: ${f.text}`),
    ...figures
      .filter((f) => f.status === "web")
      .map((f) => `From the web, not verified: ${f.text}`),
    ...unsupported.map((claim) => `Not supported by the evidence: ${claim}`),
    ...(uncited ? ["The answer cites no evidence."] : []),
    ...skipped.flatMap((name) => SKIPPED[name] ?? []),
  ];
  if (!flags.length) return null;
  return (
    <ul
      className="list-disc rounded-md border-l-4 border-warning bg-muted py-2 pr-3 pl-7 text-sm"
      aria-label="Checks"
    >
      {flags.map((flag, i) => (
        <li key={i}>{flag}</li>
      ))}
    </ul>
  );
}
