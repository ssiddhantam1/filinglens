import { type ChangeEvent, useCallback, useEffect, useState } from "react";

import { type Filing, jobError, listFilings, uploadFiling } from "./api";
import { Badge } from "./components/ui/badge";
import { Card } from "./components/ui/card";

const LABELS = { queued: "Waiting", running: "Reading…", done: "Ready", failed: "Failed" };
const TONES = {
  queued: "muted",
  running: "muted",
  done: "success",
  failed: "destructive",
} as const;

export function Filings({ pollMs }: { pollMs: number }) {
  const [filings, setFilings] = useState<Filing[]>([]);
  const [error, setError] = useState("");

  const refresh = useCallback(async () => {
    try {
      setFilings(await listFilings());
    } catch (reason) {
      setError((reason as Error).message);
    }
  }, []);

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
    <Card>
      <section className="flex flex-col gap-2">
        <h2 className="font-semibold">Filings</h2>
        <label className="text-sm text-muted-foreground">
          Upload a Filing (PDF)
          <input
            type="file"
            accept="application/pdf"
            onChange={upload}
            className="mt-1 block w-full cursor-pointer text-sm file:mr-2 file:cursor-pointer file:rounded-md file:border file:border-border file:bg-card file:px-3 file:py-1.5 file:text-foreground"
          />
        </label>
        {error && (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        )}
        <ul className="divide-y divide-border">
          {filings.map((filing) => (
            <li key={filing.id} className="flex flex-wrap justify-between gap-2 py-2 text-sm">
              <span className="min-w-0 break-words">{filing.name}</span>
              <Badge variant={TONES[filing.status]}>{LABELS[filing.status]}</Badge>
              {filing.status === "failed" && (
                <FailureReason key={filing.job_id} id={filing.job_id} />
              )}
            </li>
          ))}
        </ul>
      </section>
    </Card>
  );
}

function FailureReason({ id }: { id: string }) {
  const [reason, setReason] = useState("");
  useEffect(() => {
    jobError(id).then(setReason, () => setReason("Ingestion failed."));
  }, [id]);
  return <small className="w-full text-destructive">{reason}</small>;
}
