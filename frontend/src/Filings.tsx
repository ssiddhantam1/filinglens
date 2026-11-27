import { ChevronDown, FileText, Upload } from "lucide-react";
import { type ChangeEvent, useCallback, useEffect, useState } from "react";

import { type Filing, jobError, listFilings, uploadFiling } from "./api";
import { Badge } from "./components/ui/badge";

const LABELS = { queued: "Waiting", running: "Reading…", done: "Ready", failed: "Failed" };
const TONES = {
  queued: "muted",
  running: "muted",
  done: "success",
  failed: "destructive",
} as const;

const SUMMARY = [
  ["done", "ready"],
  ["running", "reading"],
  ["queued", "waiting"],
  ["failed", "failed"],
] as const;

/** For example "3 ready · 1 failed", so the closed list still says how Ingestion is going. */
function summary(filings: Filing[]) {
  return SUMMARY.flatMap(([status, label]) => {
    const count = filings.filter((f) => f.status === status).length;
    return count ? [`${count} ${label}`] : [];
  }).join(" · ");
}

export function Filings({
  pollMs,
  onReady,
  onChunks,
}: {
  pollMs: number;
  onReady?: (names: string[]) => void;
  onChunks: (filingId: string) => void;
}) {
  const [filings, setFilings] = useState<Filing[]>([]);
  const [error, setError] = useState("");

  const refresh = useCallback(async () => {
    try {
      const listed = await listFilings();
      setFilings(listed);
      onReady?.(listed.filter((f) => f.status === "done").map((f) => f.name));
    } catch (reason) {
      setError((reason as Error).message);
    }
  }, [onReady]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const working = filings.some((f) => f.status === "queued" || f.status === "running");
  useEffect(() => {
    if (!working) return;
    const timer = setInterval(() => void refresh(), pollMs);
    return () => clearInterval(timer);
  }, [working, refresh, pollMs]);

  async function upload(change: ChangeEvent<HTMLInputElement>) {
    const input = change.target;
    const file = input.files?.[0];
    if (!file) return;
    setError("");
    try {
      await uploadFiling(file);
      await refresh();
    } catch (reason) {
      setError((reason as Error).message);
    }
    input.value = ""; // so the same file can be chosen again
  }

  return (
    <section className="flex flex-col gap-2 border-t border-border pt-3">
      <label className="flex cursor-pointer items-center justify-center gap-2 rounded-lg border-2 border-dashed border-border p-2.5 text-sm font-semibold text-primary hover:bg-muted focus-within:ring-2 focus-within:ring-ring">
        <Upload aria-hidden className="size-4" />
        Upload a Filing (PDF)
        <input type="file" accept="application/pdf" onChange={upload} className="sr-only" />
      </label>
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}
      <details className="group rounded-lg border border-border bg-card">
        <summary className="flex cursor-pointer list-none items-center gap-2 rounded-lg px-3 py-2 outline-none focus-visible:ring-2 focus-visible:ring-ring [&::-webkit-details-marker]:hidden">
          <div className="min-w-0 flex-1">
            <h2 className="text-sm font-semibold">Filings ({filings.length})</h2>
            <p className="text-xs text-muted-foreground">
              {summary(filings) || "Nothing uploaded yet"}
            </p>
          </div>
          <ChevronDown
            aria-hidden
            className="size-4 text-muted-foreground transition-transform group-open:rotate-180"
          />
        </summary>
        <ul className="divide-y divide-border border-t border-border px-3 empty:hidden">
          {filings.map((filing) => (
            <li key={filing.id} className="flex gap-2 py-2 text-sm">
              <FileText aria-hidden className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
              <div className="flex min-w-0 flex-1 flex-col items-start gap-1">
                <span className="max-w-full break-words">{filing.name}</span>
                <Badge variant={TONES[filing.status]}>{LABELS[filing.status]}</Badge>
                {filing.status === "done" && (
                  <button
                    aria-label={`View chunks of ${filing.name}`}
                    className="cursor-pointer rounded text-xs font-semibold text-primary outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring"
                    onClick={() => onChunks(filing.id)}
                  >
                    View chunks
                  </button>
                )}
                {filing.status === "failed" && (
                  <FailureReason key={filing.job_id} id={filing.job_id} />
                )}
              </div>
            </li>
          ))}
        </ul>
      </details>
    </section>
  );
}

function FailureReason({ id }: { id: string }) {
  const [reason, setReason] = useState("");
  useEffect(() => {
    jobError(id).then(setReason, () => setReason("Ingestion failed."));
  }, [id]);
  return <small className="w-full text-destructive">{reason}</small>;
}
