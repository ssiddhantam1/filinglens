import { SendHorizontal } from "lucide-react";
import { type FormEvent, useEffect, useState } from "react";

import { askQuestion, type Checks, type Citation, readConversation, Refused } from "./api";
import { Button } from "./components/ui/button";
import { Card } from "./components/ui/card";
import { Input } from "./components/ui/input";
import { cn } from "./lib/utils";
import { Flags } from "./Flags";
import { Source } from "./Source";

type Exchange = {
  question: string;
  answer: string;
  citations: Citation[];
  steps: string[]; // only known while an Answer is being written
  checks?: Checks;
  finished: boolean;
  error?: string;
};

export function Chat({
  conversationId,
  onAnswered,
  onGone,
}: {
  conversationId?: string;
  onAnswered: (conversationId: string) => void;
  onGone: () => void; // the Conversation no longer exists
}) {
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(conversationId !== undefined);
  const [loadError, setLoadError] = useState("");
  // The Conversation shown at first; later changes come from Answers given here.
  const [opened] = useState(conversationId);

  useEffect(() => {
    if (!opened) return;
    readConversation(opened).then(
      (answers) => {
        setExchanges(
          answers.map(({ question, content, citations, ...checks }) => ({
            question,
            answer: content,
            citations,
            checks,
            steps: [],
            finished: true,
          })),
        );
        setLoading(false);
      },
      (reason: Error) => setLoadError(reason.message),
    );
  }, [opened]);

  async function ask(submit: FormEvent) {
    submit.preventDefault();
    const asked = question.trim();
    if (!asked || busy || loading) return;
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
      await askQuestion(asked, conversationId, (event) => {
        if (event.type === "step") {
          update((e) => ({ steps: [...e.steps, event.message] }));
        } else if (event.type === "generating") {
          update((e) => ({ answer: event.restart ? "" : e.answer + event.delta }));
        } else if (event.type === "done") {
          const { content, citations, figures, unsupported, uncited, skipped } = event;
          const checks = { figures, unsupported, uncited, skipped };
          update(() => ({ answer: content, citations, checks, finished: true }));
          onAnswered(event.conversation_id);
        } else if (event.type === "error") {
          update(() => ({ error: event.message }));
        }
      });
    } catch (reason) {
      update(() => ({ error: (reason as Error).message }));
      if (conversationId && reason instanceof Refused && reason.status === 404) onGone();
    }
    setBusy(false);
  }

  return (
    <section
      aria-label="Conversation"
      className="flex min-h-[60dvh] min-w-0 flex-col gap-4 md:min-h-[calc(100dvh-6.5rem)]"
    >
      {loadError && (
        <p role="alert" className="text-sm text-destructive">
          {loadError}
        </p>
      )}
      {loading && !loadError && <p className="text-sm text-muted-foreground">Loading…</p>}
      {!loading && exchanges.length === 0 && (
        <div className="m-auto max-w-sm text-center">
          <h2 className="font-semibold">Ask about your Filings</h2>
          <p className="text-sm text-muted-foreground">
            Every claim is cited, so you can check it against its source.
          </p>
        </div>
      )}
      {exchanges.map((exchange, i) => (
        <Answer key={i} exchange={exchange} />
      ))}
      <form onSubmit={ask} className="sticky bottom-0 mt-auto flex gap-2 bg-background py-3">
        <Input
          aria-label="Question"
          placeholder="Ask about your Filings"
          maxLength={2000}
          value={question}
          onChange={(change) => setQuestion(change.target.value)}
          className="h-11"
        />
        <Button className="h-11" disabled={busy || loading}>
          <SendHorizontal aria-hidden /> Ask
        </Button>
      </form>
    </section>
  );
}

function Answer({ exchange }: { exchange: Exchange }) {
  const [open, setOpen] = useState<number>();
  const shown = exchange.citations.find((c) => c.marker === open);

  return (
    <article className="flex flex-col gap-2">
      <h3 className="max-w-[85%] self-end rounded-xl bg-primary px-4 py-2 text-sm break-words text-primary-foreground">
        {exchange.question}
      </h3>
      {/* On wide screens the Evidence opened from a Citation sits beside the Answer. */}
      <Card
        className={cn(
          "flex flex-col gap-3",
          shown && "lg:grid lg:grid-cols-[minmax(0,1fr)_18rem] lg:items-start",
        )}
      >
        <div className="flex min-w-0 flex-col gap-3">
          {exchange.steps.length > 0 && (
            <details
              role="group"
              aria-label="Steps"
              open={!exchange.finished}
              className="text-sm text-muted-foreground"
            >
              <summary className="cursor-pointer font-medium">Steps</summary>
              <ol className="mt-1 list-decimal pl-5">
                {exchange.steps.map((step, i) => (
                  <li key={i}>
                    {step}
                    {!exchange.finished &&
                      !exchange.error &&
                      i === exchange.steps.length - 1 &&
                      "…"}
                  </li>
                ))}
              </ol>
            </details>
          )}
          {/* Split on markers so each one that resolves becomes a button. */}
          <p className="leading-relaxed break-words whitespace-pre-wrap">
            {exchange.answer.split(/(\[\d+\])/).map((part, i) => {
              const marker = Number(/^\[(\d+)\]$/.exec(part)?.[1]);
              return exchange.citations.some((c) => c.marker === marker) ? (
                <button
                  key={i}
                  className="mx-0.5 cursor-pointer rounded-full border border-primary px-1.5 align-super text-xs text-primary outline-none hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring aria-expanded:bg-primary aria-expanded:text-primary-foreground"
                  aria-label={`Citation ${marker}`}
                  aria-expanded={open === marker}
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
          {exchange.error && (
            <p role="alert" className="text-sm text-destructive">
              {exchange.error}
            </p>
          )}
        </div>
        {shown && (
          <aside
            aria-label={`Evidence ${shown.marker}`}
            className="flex flex-col gap-2 rounded-md border-l-4 border-primary bg-muted p-3 text-sm"
          >
            <blockquote className="max-h-60 overflow-y-auto break-words whitespace-pre-wrap">
              {shown.evidence.text}
            </blockquote>
            <Source evidence={shown.evidence} />
          </aside>
        )}
      </Card>
    </article>
  );
}
