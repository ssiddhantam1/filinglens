import { type FormEvent, useState } from "react";

import { askQuestion, type Checks, type Citation } from "./api";
import { Flags } from "./Flags";
import { Source } from "./Source";

type Exchange = {
  question: string;
  answer: string;
  citations: Citation[];
  steps: string[];
  checks?: Checks;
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
      { question: asked, answer: "", citations: [], steps: [], finished: false },
    ]);
    try {
      await askQuestion(asked, (event) => {
        if (event.type === "step") {
          update((e) => ({ steps: [...e.steps, event.message] }));
        } else if (event.type === "generating") {
          update((e) => ({ answer: event.restart ? "" : e.answer + event.delta }));
        } else if (event.type === "done") {
          const { content, citations, figures, unsupported, uncited, skipped } = event;
          const checks = { figures, unsupported, uncited, skipped };
          update(() => ({ answer: content, citations, checks, finished: true }));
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
          {exchange.steps.map((step, i) => (
            <li key={i}>
              {step}
              {!exchange.finished && !exchange.error && i === exchange.steps.length - 1 && "…"}
            </li>
          ))}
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
      {exchange.checks && <Flags {...exchange.checks} />}
      {exchange.error && <p role="alert">{exchange.error}</p>}
      {shown && (
        <aside aria-label={`Evidence ${shown.marker}`}>
          <blockquote>{shown.evidence.text}</blockquote>
          <Source evidence={shown.evidence} />
        </aside>
      )}
    </article>
  );
}
