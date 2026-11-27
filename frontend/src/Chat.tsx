import { Activity, ArrowUp, Check, Hourglass, LoaderCircle } from "lucide-react";
import { type FormEvent, useEffect, useRef, useState } from "react";

import { AnswerText } from "./AnswerText";
import { askQuestion, type Checks, type Citation, readConversation, Refused } from "./api";
import { Button } from "./components/ui/button";
import { Card } from "./components/ui/card";
import { CopyButton } from "./CopyButton";
import { Input } from "./components/ui/input";
import { bySource, EvidencePanel, sourceLabel } from "./Evidence";
import { Flags } from "./Flags";
import { cn } from "./lib/utils";

type Exchange = {
  question: string;
  answer: string;
  citations: Citation[];
  steps: string[]; // only known while an Answer is being written
  checks?: Checks;
  finished: boolean;
  error?: string;
  traceId?: string | null; // of the run, answered or not
};

/** One Citation of one Exchange. */
type Chosen = { exchange: number; marker: number };

export function Chat({
  conversationId,
  suggestions = [],
  onAnswered,
  onGone,
  onTrace,
}: {
  conversationId?: string;
  suggestions?: string[];
  onAnswered: (conversationId: string) => void;
  onGone: () => void; // the Conversation no longer exists
  onTrace: (traceId: string) => void;
}) {
  const [exchanges, setExchanges] = useState<Exchange[]>([]);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(conversationId !== undefined);
  const [loadError, setLoadError] = useState("");
  // undefined: nothing chosen yet, so the newest source is previewed. null: closed.
  const [chosen, setChosen] = useState<Chosen | null>();
  // The Conversation shown at first; later changes come from Answers given here.
  const [opened] = useState(conversationId);
  const feed = useRef<HTMLDivElement>(null);
  const following = useRef(true); // until the analyst scrolls up to read

  useEffect(() => {
    if (following.current && feed.current) feed.current.scrollTop = feed.current.scrollHeight;
  }, [exchanges]);

  useEffect(() => {
    if (!opened) return;
    readConversation(opened).then(
      (answers) => {
        setExchanges(
          answers.map(({ id, trace_id, question, content, citations, ...checks }) => ({
            traceId: trace_id,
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

  async function ask(asked: string) {
    if (!asked || busy || loading) return;
    setBusy(true);
    setChosen(undefined);
    following.current = true;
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
          const traceId = event.trace_id;
          update(() => ({ answer: content, citations, checks, finished: true, traceId }));
          onAnswered(event.conversation_id);
        } else if (event.type === "error") {
          update(() => ({ error: event.message, traceId: event.trace_id }));
        }
      });
    } catch (reason) {
      update(() => ({ error: (reason as Error).message }));
      if (conversationId && reason instanceof Refused && reason.status === 404) onGone();
    }
    setBusy(false);
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (busy || loading) return;
    setQuestion("");
    void ask(question.trim());
  }

  const newest = exchanges.findLastIndex((e) => e.citations.length > 0);
  const preview = newest < 0 ? undefined : exchanges[newest].citations[0];
  const shown =
    chosen === undefined
      ? preview
      : exchanges[chosen?.exchange ?? -1]?.citations.find((c) => c.marker === chosen?.marker);

  function cite(exchange: number, marker: number) {
    const same = chosen?.exchange === exchange && chosen.marker === marker;
    setChosen(same ? null : { exchange, marker });
  }

  return (
    <>
      <section aria-label="Conversation" className="flex min-h-0 min-w-0 flex-col">
        <div
          ref={feed}
          className="flex min-h-0 flex-1 flex-col overflow-y-auto px-4 py-4 md:px-7 md:py-6"
          onScroll={({ currentTarget: at }) => {
            following.current = at.scrollHeight - at.scrollTop - at.clientHeight < 60;
          }}
        >
          <div className="mx-auto flex w-full max-w-3xl flex-1 flex-col gap-7">
            {loadError && (
              <p role="alert" className="text-sm text-destructive">
                {loadError}
              </p>
            )}
            {loading && !loadError && <p className="text-sm text-muted-foreground">Loading…</p>}
            {!loading && exchanges.length === 0 && (
              <div className="my-auto flex flex-col gap-2">
                <h2 className="text-2xl font-semibold tracking-tight">Ask about your Filings</h2>
                <p className="mb-3 text-muted-foreground">
                  Claims are cited, so you can check each one against its source.
                </p>
                {suggestions.map((suggestion) => (
                  <button
                    key={suggestion}
                    className="cursor-pointer rounded-xl border border-border bg-card px-4 py-3 text-left text-sm outline-none hover:border-primary focus-visible:ring-2 focus-visible:ring-ring"
                    onClick={() => void ask(suggestion)}
                  >
                    {suggestion}
                  </button>
                ))}
              </div>
            )}
            {exchanges.map((exchange, i) => (
              <Answer
                key={i}
                exchange={exchange}
                open={chosen?.exchange === i ? chosen.marker : undefined}
                onCite={(marker) => cite(i, marker)}
                onTrace={onTrace}
                onRetry={
                  !busy && i === exchanges.length - 1
                    ? () => void ask(exchange.question)
                    : undefined
                }
              />
            ))}
          </div>
        </div>
        <form
          onSubmit={submit}
          className="mx-auto mb-3 flex w-[calc(100%-2rem)] max-w-3xl gap-2 rounded-2xl border border-border bg-card p-1.5 shadow-lg shadow-slate-900/5 focus-within:border-primary"
        >
          <Input
            aria-label="Question"
            placeholder="Ask about your Filings"
            maxLength={2000}
            value={question}
            onChange={(change) => setQuestion(change.target.value)}
            className="h-11 border-0 focus-visible:ring-0"
          />
          <Button className="h-11 rounded-xl px-5" disabled={busy || loading}>
            <ArrowUp aria-hidden /> Ask
          </Button>
        </form>
      </section>
      <EvidencePanel
        citation={shown}
        pinned={chosen !== undefined}
        onClose={() => setChosen(null)}
      />
    </>
  );
}

function Answer({
  exchange,
  open,
  onCite,
  onRetry,
  onTrace,
}: {
  exchange: Exchange;
  open?: number;
  onCite: (marker: number) => void;
  onRetry?: () => void;
  onTrace: (traceId: string) => void;
}) {
  const { steps, finished, error, answer, citations, checks, traceId } = exchange;
  const working = !finished && !error;
  const limited = error !== undefined && /rate.?limit/i.test(error);

  return (
    <article className="flex flex-col gap-3">
      {/* The Question sits on the right and everything about the Answer on the left. */}
      <h3 className="max-w-[85%] self-end rounded-2xl rounded-br-sm bg-primary px-4 py-2.5 text-[15px] leading-relaxed font-medium break-words text-primary-foreground">
        {exchange.question}
      </h3>
      {steps.length > 0 && <Steps steps={steps} working={working} finished={finished} />}
      {(answer || checks) && (
        <Card className="flex max-w-full min-w-0 flex-col gap-4 self-start rounded-bl-sm md:max-w-[92%] md:p-5">
          <AnswerText
            text={answer}
            markers={citations.map((c) => c.marker)}
            figures={checks?.figures}
            open={open}
            onCite={onCite}
          />
          {checks && <Flags {...checks} />}
          {citations.length > 0 && (
            <ul aria-label="Sources" className="flex flex-wrap gap-2 border-t border-border pt-3">
              {bySource(citations).map((group) => {
                const markers = group.map((c) => c.marker);
                const active = open !== undefined && markers.includes(open);
                return (
                  <li key={markers[0]} className="max-w-full">
                    <button
                      aria-label={`Show source ${markers.join(", ")}`}
                      className={cn(
                        "flex max-w-full cursor-pointer gap-1.5 rounded-lg border border-border px-2.5 py-1 text-xs outline-none hover:border-primary focus-visible:ring-2 focus-visible:ring-ring",
                        active && "border-primary bg-accent",
                      )}
                      onClick={() => onCite(active ? open : markers[0])}
                    >
                      <b className="text-primary">{markers.join(" ")}</b>
                      <span className="truncate">{sourceLabel(group[0])}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </Card>
      )}
      {finished && answer && (
        <div className="flex flex-wrap items-center gap-1">
          <CopyButton answer={answer} />
          {traceId && <TraceLink traceId={traceId} onTrace={onTrace} />}
        </div>
      )}
      {error &&
        (limited ? (
          <div
            role="alert"
            className="flex max-w-full gap-3 self-start rounded-xl border border-warning/40 bg-warning/10 p-4 text-sm md:max-w-[92%]"
          >
            <Hourglass aria-hidden className="size-5 shrink-0 text-warning" />
            <div className="flex flex-col items-start gap-2">
              <p className="font-semibold">Free model limit reached</p>
              <p>{error}</p>
              {onRetry && (
                <Button variant="outline" size="sm" onClick={onRetry}>
                  Try again
                </Button>
              )}
            </div>
          </div>
        ) : (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        ))}
      {error && traceId && <TraceLink traceId={traceId} onTrace={onTrace} />}
    </article>
  );
}

/** What the agent is doing, shown as it happens and folded away once the Answer is done. */
function Steps({
  steps,
  working,
  finished,
}: {
  steps: string[];
  working: boolean;
  finished: boolean;
}) {
  const count = `${steps.length} ${steps.length === 1 ? "step" : "steps"}`;
  return (
    <details role="group" aria-label="Steps" open={!finished} className="text-sm">
      <summary className="flex cursor-pointer list-none items-center gap-2 font-semibold [&::-webkit-details-marker]:hidden">
        {working ? (
          <LoaderCircle aria-hidden className="size-4 animate-spin text-primary" />
        ) : (
          finished && <Check aria-hidden className="size-4 text-success" />
        )}
        {working ? "Researching" : finished ? `Researched in ${count}` : `Stopped after ${count}`}
        <span aria-hidden className="text-muted-foreground">
          ▾
        </span>
      </summary>
      <ol className="mt-2 ml-2 border-l-2 border-border">
        {steps.map((step, i) => {
          const current = working && i === steps.length - 1;
          // "Searching the web", or a first search that includes it.
          const web = /\bthe web\b/.test(step);
          return (
            <li
              key={i}
              aria-current={current ? "step" : undefined}
              data-source={web ? "web" : undefined}
              className={cn(
                "relative py-1 pl-4 text-muted-foreground before:absolute before:top-2.5 before:-left-1.5 before:size-2.5 before:rounded-full before:bg-success",
                current &&
                  "font-semibold text-primary before:animate-pulse before:bg-primary before:ring-4 before:ring-accent",
                // The colour of web Citations: what the web says is not verified.
                web && "before:bg-web",
                web && current && "text-web before:ring-web/20",
              )}
            >
              {step}
            </li>
          );
        })}
      </ol>
    </details>
  );
}

/** Opens a run's steps, naming its trace so it can be quoted. */
function TraceLink({ traceId, onTrace }: { traceId: string; onTrace: (traceId: string) => void }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button variant="ghost" size="sm" onClick={() => onTrace(traceId)}>
        <Activity aria-hidden /> View trace
      </Button>
      <span className="font-mono text-xs break-all text-muted-foreground">
        Trace {traceId.slice(0, 8)}
      </span>
    </div>
  );
}
