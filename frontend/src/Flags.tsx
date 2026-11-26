import type { Checks } from "./api";

const SKIPPED: Record<string, string> = {
  routing: "Only your Filings were searched: the router was unavailable.",
  grading: "The evidence was not checked for gaps.",
  table: "SEC financial data could not be searched.",
  web: "The web could not be searched.",
  verification: "Claims were not checked against their sources.",
  rewrite: "The answer could not be rewritten to fix the problems below.",
};

/** What the analyst should not take on trust. */
export function Flags({ figures, unsupported, skipped }: Checks) {
  const flags = [
    ...figures.filter((f) => f.status === "unverified").map((f) => `Unverified figure: ${f.text}`),
    ...figures
      .filter((f) => f.status === "web")
      .map((f) => `From the web, not verified: ${f.text}`),
    ...unsupported.map((claim) => `Not supported by the evidence: ${claim}`),
    ...skipped.flatMap((name) => SKIPPED[name] ?? []),
  ];
  if (!flags.length) return null;
  return (
    <ul className="flags" aria-label="Checks">
      {flags.map((flag, i) => (
        <li key={i}>{flag}</li>
      ))}
    </ul>
  );
}
