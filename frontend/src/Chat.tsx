import { type FormEvent, useState } from "react";

import { askQuestion, type Citation, filingPageUrl } from "./api";

type Exchange = {
  question: string;
  answer: string;
  citations: Citation[];
  searched: boolean;
  evidenceCount?: number;
  finished: boolean;
  error?: string;
};

export function Chat() {
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);

  async function ask(submit: FormEvent) {
    submit.preventDefault();
    const asked = question.trim();
    if (!asked || busy) return;
    setQuestion("");
    setBusy(true);
    const index = exchanges.length;
    const update = (change: (e: Exchange) => Partial<Exchange>) =>
      setExchanges((all) => all.map((e, i) => (i === index ? { ...e, ...change(e) } : e)));
    setExchanges((all) => [
      ...all,
      { question: asked, answer: "", citations: [], searched: false, finished: false },
    ]);
    try {
      await askQuestion(asked, (event) => {
        if (event.type === "generating") {
          update((e) => ({
            searched: true,
            answer: e.answer + event.delta,
            evidenceCount: event.evidence_count ?? e.evidenceCount,
          }));
        } else if (event.type === "done") {
          update(() => ({ answer: event.content, citations: event.citations, finished: true }));
        } else if (event.type === "error") {
          update(() => ({ error: event.message }));
        }
      });
    } catch (reason) {
      update(() => ({ error: (reason as Error).message }));
    }
    setBusy(false);
  }

  return (
    <section className="chat">
      {exchanges.map((exchange, i) => (
        <Answer key={i} exchange={exchange} />
      ))}
      <form onSubmit={ask}>
        <input
          aria-label="Question"
          placeholder="Ask about your Filings"
          maxLength={2000}
          value={question}
          onChange={(change) => setQuestion(change.target.value)}
        />
        <button disabled={busy}>Ask</button>
      </form>
    </section>
  );
}

function Answer({ exchange }: { exchange: Exchange }) {
  const [open, setOpen] = useState<number>();
  const shown = exchange.citations.find((c) => c.marker === open);

  return (
    <article>
      <h3>{exchange.question}</h3>
      <details role="group" aria-label="Steps" open={!exchange.finished}>
        <summary>Steps</summary>
        <ol>
          <li>{exchange.searched ? "Searched your Filings" : "Searching your Filings…"}</li>
          {exchange.searched && (
            <li>
              {exchange.finished ? "Wrote" : "Writing"} the answer from {exchange.evidenceCount}{" "}
              pieces of evidence
            </li>
          )}
        </ol>
      </details>
      {/* Split on markers so each one that resolves becomes a button. */}
      <p className="answer">
        {exchange.answer.split(/(\[\d+\])/).map((part, i) => {
          const marker = Number(/^\[(\d+)\]$/.exec(part)?.[1]);
          return exchange.citations.some((c) => c.marker === marker) ? (
            <button
              key={i}
              className="citation"
              aria-label={`Citation ${marker}`}
              onClick={() => setOpen(open === marker ? undefined : marker)}
            >
              {marker}
            </button>
          ) : (
            part
          );
        })}
      </p>
      {exchange.error && <p role="alert">{exchange.error}</p>}
      {shown && (
        <aside aria-label={`Evidence ${shown.marker}`}>
          <blockquote>{shown.evidence.text}</blockquote>
          <a
            href={filingPageUrl(shown.evidence.location.filing_id, shown.evidence.location.page)}
            target="_blank"
            rel="noreferrer"
          >
            {shown.evidence.location.filing_name}, page {shown.evidence.location.page}
          </a>
        </aside>
      )}
    </article>
  );
}
