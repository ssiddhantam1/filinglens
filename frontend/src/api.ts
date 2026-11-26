export type Filing = {
  id: string;
  name: string;
  status: "queued" | "running" | "done" | "failed";
  job_id: string;
};

export type Evidence = {
  kind: "passage" | "table_row";
  text: string;
  location: { filing_id: string; filing_name: string; page: number; row: string | null };
};

export type Citation = { marker: number; evidence: Evidence };

/** The typed server-sent events of an Answer. */
export type AnswerEvent =
  | { type: "retrieving" }
  | { type: "generating"; delta: string; evidence_count?: number }
  | { type: "done"; answer_id: string; content: string; citations: Citation[] }
  | { type: "error"; message: string };

async function checked(response: Response): Promise<Response> {
  if (response.ok) return response;
  const body = await response.json().catch(() => null);
  const detail = typeof body?.detail === "string" ? body.detail : null;
  throw new Error(detail ?? `The server answered with status ${response.status}.`);
}

export async function listFilings(): Promise<Filing[]> {
  return (await checked(await fetch("/api/filings"))).json();
}

export async function uploadFiling(file: File): Promise<void> {
  const body = new FormData();
  body.append("file", file);
  await checked(await fetch("/api/filings", { method: "POST", body }));
}

export async function jobError(jobId: string): Promise<string> {
  const job = await (await checked(await fetch(`/api/jobs/${jobId}`))).json();
  return job.error ?? "Ingestion failed.";
}

export const filingPageUrl = (filingId: string, page: number) =>
  `/api/filings/${filingId}/file#page=${page}`;

export async function askQuestion(question: string, onEvent: (event: AnswerEvent) => void) {
  const response = await checked(
    await fetch("/api/questions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    }),
  );
  const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  let finished = false;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    const blocks = (buffer + value).split("\n\n");
    buffer = blocks.pop()!;
    for (const block of blocks) {
      const type = /^event: (.*)$/m.exec(block)?.[1];
      const data = /^data: (.*)$/m.exec(block)?.[1];
      if (!type || !data) continue;
      finished ||= type === "done" || type === "error";
      onEvent({ type, ...JSON.parse(data) } as AnswerEvent);
    }
  }
  if (!finished) throw new Error("The answer stopped before finishing.");
}
