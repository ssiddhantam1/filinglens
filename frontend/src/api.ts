export type Filing = {
  id: string;
  name: string;
  status: "queued" | "running" | "done" | "failed";
  job_id: string;
};

export type Chunk = {
  id: string;
  kind: "text" | "table";
  text: string;
  page: number;
  tokens: number; // an estimate
};

export async function listChunks(filingId: string): Promise<Chunk[]> {
  return (await checked(await fetch(`/api/filings/${filingId}/chunks`))).json();
}

export type Evidence = { text: string } & (
  | {
      kind: "passage" | "table_row";
      location: { filing_id: string; filing_name: string; page: number; row: string | null };
    }
  | {
      kind: "query_row";
      location: { dataset: string; query: string; row: number; url: string | null };
    }
  | { kind: "web"; location: { url: string; title: string } }
);

export type Citation = { marker: number; evidence: Evidence };

/** What the Number check and verification found, and what had to be passed over. */
export type Checks = {
  figures: { text: string; status: "verified" | "calculated" | "web" | "unverified" }[];
  unsupported: string[];
  uncited: boolean;
  skipped: string[];
};

/** The typed server-sent events of an Answer. */
export type AnswerEvent =
  | { type: "step"; step: string; message: string }
  | { type: "generating"; delta: string; restart?: boolean }
  | ({
      type: "done";
      answer_id: string;
      trace_id: string | null;
      conversation_id: string;
      content: string;
      citations: Citation[];
    } & Checks)
  | { type: "error"; message: string; trace_id?: string };

export type Account = { id: string; email: string };

let sessionEnded = () => {};
/** Calls `listener` whenever the server stops accepting the session. */
export function onSessionEnd(listener: () => void) {
  sessionEnded = listener;
}

/** The signed-in account, or null when there is none. */
export async function currentAccount(): Promise<Account | null> {
  const response = await fetch("/api/auth/me");
  return response.status === 401 ? null : (await checked(response)).json();
}

export async function signIn(
  action: "login" | "register",
  email: string,
  password: string,
): Promise<Account> {
  const response = await fetch(`/api/auth/${action}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  return (await checked(response)).json();
}

export async function signOut(): Promise<void> {
  await checked(await fetch("/api/auth/logout", { method: "POST" }));
}

/** A refusal from the server, with its status. */
export class Refused extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function checked(response: Response): Promise<Response> {
  if (response.ok) return response;
  if (response.status === 401) sessionEnded();
  const body = await response.json().catch(() => null);
  const detail = typeof body?.detail === "string" ? body.detail : null;
  throw new Refused(
    detail ?? `The server answered with status ${response.status}.`,
    response.status,
  );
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

export type ConversationSummary = { id: string; title: string };

export type SavedAnswer = {
  id: string;
  trace_id: string | null; // while the run's steps are kept
  question: string;
  content: string;
  citations: Citation[];
} & Checks;

export async function listConversations(): Promise<ConversationSummary[]> {
  return (await checked(await fetch("/api/conversations"))).json();
}

export async function readConversation(id: string): Promise<SavedAnswer[]> {
  return (await (await checked(await fetch(`/api/conversations/${id}`))).json()).answers;
}

export async function deleteConversation(id: string): Promise<void> {
  await checked(await fetch(`/api/conversations/${id}`, { method: "DELETE" }));
}

export async function askQuestion(
  question: string,
  conversationId: string | undefined,
  onEvent: (event: AnswerEvent) => void,
) {
  const response = await checked(
    await fetch("/api/questions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, conversation_id: conversationId }),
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

export type TraceSummary = {
  trace_id: string;
  answer_id: string | null; // null when the Question was not answered
  error: string | null;
  question: string;
  asked_at: string;
  ms: number;
  tokens: number;
  errors: number;
};

/** One step of how an Answer was made. Times are in milliseconds from when it began. */
export type TraceStep = {
  id: string;
  parent_id: string | null;
  name: string;
  started_ms: number;
  ms: number;
  model: string | null;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  evidence: number | null;
  detail: string | null;
  input: unknown;
  output: unknown;
  error: string | null;
};

export type Trace = {
  trace_id: string;
  question: string;
  error: string | null;
  steps: TraceStep[];
};

export async function listTraces(): Promise<TraceSummary[]> {
  return (await checked(await fetch("/api/traces"))).json();
}

export async function readTrace(traceId: string): Promise<Trace> {
  return (await checked(await fetch(`/api/traces/${traceId}`))).json();
}
