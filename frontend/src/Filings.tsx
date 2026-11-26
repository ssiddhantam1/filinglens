import { type ChangeEvent, useCallback, useEffect, useState } from "react";

import { type Filing, jobError, listFilings, uploadFiling } from "./api";

const LABELS = { queued: "Waiting", running: "Reading…", done: "Ready", failed: "Failed" };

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
    <section className="filings">
      <h2>Filings</h2>
      <label className="upload">
        Upload a Filing (PDF)
        <input type="file" accept="application/pdf" onChange={upload} />
      </label>
      {error && <p role="alert">{error}</p>}
      <ul>
        {filings.map((filing) => (
          <li key={filing.id}>
            <span>{filing.name}</span>
            <span className={`status ${filing.status}`}>{LABELS[filing.status]}</span>
            {filing.status === "failed" && <FailureReason key={filing.job_id} id={filing.job_id} />}
          </li>
        ))}
      </ul>
    </section>
  );
}

function FailureReason({ id }: { id: string }) {
  const [reason, setReason] = useState("");
  useEffect(() => {
    jobError(id).then(setReason, () => setReason("Ingestion failed."));
  }, [id]);
  return <small>{reason}</small>;
}
