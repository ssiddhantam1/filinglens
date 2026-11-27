import { ChevronRight } from "lucide-react";
import { useEffect, useState } from "react";

import { listTraces, readTrace, type Trace, type TraceStep, type TraceSummary } from "./api";
import { Card } from "./components/ui/card";
import { cn } from "./lib/utils";
import { CopyText, Payload } from "./Payload";

const NAMES: Record<string, string> = {
  answer: "Whole answer",
  route: "Choose sources",
  search: "Search",
  retrieval: "Filing retrieval",
  embed: "Embedding",
  rerank: "Reranking",
  grade: "Grade evidence",
  search_again: "Search again",
  table: "SEC data",
  "table query": "SQL query",
  web: "Web",
  "web search": "Web search",
  write: "Write",
  check: "Check",
  "number check": "Number check",
  direct: "Direct reply",
  "dense search": "Meaning search",
  "keyword search": "Keyword search (BM25)",
  fusion: "Fused order",
  "rerank order": "Reranked order",
};

const name = (step: TraceStep) =>
  step.name.startsWith("chat ") ? "Model call" : (NAMES[step.name] ?? step.name);

const duration = (ms: number) =>
  ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)} s`;

const count = (n: number) => n.toLocaleString("en-US");

/** How each recent Answer was made: every step on a shared time line. */
export function Traces({ traceId }: { traceId?: string }) {
  const [recent, setRecent] = useState<TraceSummary[]>();
  const [chosen, setChosen] = useState(traceId);
  const [trace, setTrace] = useState<Trace>();
  const [listError, setListError] = useState("");
  const [error, setError] = useState("");

  useEffect(() => setChosen(traceId), [traceId]);

  useEffect(() => {
    listTraces().then(
      (found) => {
        setRecent(found);
        setChosen((current) => current ?? found[0]?.trace_id);
      },
      (reason: Error) => setListError(reason.message),
    );
  }, []);

  useEffect(() => {
    if (!chosen) return;
    let current = true; // a slower, earlier choice must not replace this one
    setTrace(undefined);
    setError("");
    readTrace(chosen).then(
      (found) => current && setTrace(found),
      (reason: Error) => current && setError(reason.message),
    );
    return () => {
      current = false;
    };
  }, [chosen]);

  return (
    <div className="grid min-h-0 flex-1 grid-cols-1 grid-rows-[minmax(0,12rem)_minmax(0,1fr)] md:grid-cols-[17rem_minmax(0,1fr)] md:grid-rows-1">
      <div className="min-h-0 overflow-y-auto border-r border-border bg-sidebar p-3">
        {listError && (
          <p role="alert" className="text-sm text-destructive">
            {listError}
          </p>
        )}
        {recent?.length === 0 && (
          <p className="px-2 text-sm text-muted-foreground">
            No traces yet. Ask a question and its steps appear here.
          </p>
        )}
        <ul aria-label="Recent questions" className="flex flex-col gap-0.5">
          {recent?.map((item) => (
            <li key={item.trace_id}>
              <button
                aria-current={item.trace_id === chosen}
                className={cn(
                  "w-full cursor-pointer rounded-lg px-2.5 py-2 text-left text-sm outline-none hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring",
                  item.trace_id === chosen && "bg-accent text-primary hover:bg-accent",
                )}
                onClick={() => setChosen(item.trace_id)}
              >
                <span className="line-clamp-2 break-words">{item.question}</span>
                {item.error && <b className="block text-xs text-destructive">Not answered</b>}
                <span className="block text-xs text-muted-foreground tabular-nums">
                  {new Date(item.asked_at).toLocaleString()} · {duration(item.ms)} ·{" "}
                  {count(item.tokens)} tokens
                  {item.errors > 0 && (
                    <b className="text-destructive">
                      {" "}
                      · {item.errors} {item.errors === 1 ? "error" : "errors"}
                    </b>
                  )}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </div>
      <section aria-label="Trace" className="min-h-0 min-w-0 overflow-y-auto p-4 md:p-6">
        {error && (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        )}
        {chosen && !trace && !error && <p className="text-sm text-muted-foreground">Loading…</p>}
        {trace && <Timeline trace={trace} />}
      </section>
    </div>
  );
}

function Timeline({ trace }: { trace: Trace }) {
  const total = Math.max(1, ...trace.steps.map((s) => s.started_ms + s.ms));
  const parents = new Map(trace.steps.map((s) => [s.id, s.parent_id]));
  const depth = (id: string | null): number => (id ? 1 + depth(parents.get(id) ?? null) : 0);
  const percent = (ms: number) => `${Number(((ms / total) * 100).toFixed(4))}%`;

  return (
    <Card className="mx-auto flex max-w-4xl flex-col gap-3 md:p-5">
      <h2 className="text-lg font-semibold break-words">{trace.question}</h2>
      <p className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        Trace ID <code className="break-all">{trace.trace_id}</code>
        <CopyText text={trace.trace_id} label="Copy ID" />
      </p>
      {trace.error && (
        <p role="alert" className="text-sm text-destructive">
          {trace.error}
        </p>
      )}
      <ol aria-label="Steps" className="flex flex-col divide-y divide-border">
        {trace.steps.map((step) => (
          <Step
            key={step.id}
            step={step}
            depth={depth(step.parent_id)}
            left={percent(step.started_ms)}
            width={percent(step.ms)}
          />
        ))}
      </ol>
    </Card>
  );
}

function Step({
  step,
  depth,
  left,
  width,
}: {
  step: TraceStep;
  depth: number;
  left: string;
  width: string;
}) {
  const [open, setOpen] = useState(false);
  const detailed = step.input !== null || step.output !== null;
  const title = name(step);

  return (
    <li className="py-2 text-sm">
      <div className="grid grid-cols-1 gap-x-4 gap-y-1 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <div className="min-w-0" style={{ paddingLeft: `${depth * 0.9}rem` }}>
          <p className={cn("font-medium", step.error && "text-destructive")}>
            {detailed ? (
              <button
                aria-expanded={open}
                aria-label={`Show ${title}`}
                className="flex cursor-pointer items-center gap-1 rounded text-left outline-none hover:text-primary focus-visible:ring-2 focus-visible:ring-ring"
                onClick={() => setOpen(!open)}
              >
                <ChevronRight
                  aria-hidden
                  className={cn("size-3.5 transition-transform", open && "rotate-90")}
                />
                <span>{title}</span>
              </button>
            ) : (
              <span className="pl-[1.125rem]">{title}</span>
            )}
          </p>
          <p className="pl-[1.125rem] text-xs text-muted-foreground">
            {[
              step.model,
              step.prompt_tokens !== null &&
                `${count(step.prompt_tokens)} in, ${count(step.completion_tokens ?? 0)} out`,
              step.evidence !== null &&
                `${step.evidence} ${step.evidence === 1 ? "piece" : "pieces"} of evidence`,
            ]
              .filter(Boolean)
              .join(" · ")}
          </p>
          {step.detail && (
            <p className="mt-1 rounded bg-muted px-2 py-1 font-mono text-xs break-words whitespace-pre-wrap">
              {step.detail}
            </p>
          )}
          {step.error && <p className="text-xs text-destructive">{step.error}</p>}
        </div>
        <div className="flex items-center gap-2">
          <div className="relative h-2.5 flex-1 rounded bg-muted">
            <div
              data-testid="bar"
              className={cn(
                "absolute inset-y-0 min-w-0.5 rounded",
                step.error ? "bg-destructive" : step.model ? "bg-primary" : "bg-primary/40",
                step.name.startsWith("web") && !step.error && "bg-web",
              )}
              style={{ left, width }}
            />
          </div>
          <span className="w-16 shrink-0 text-right text-xs text-muted-foreground tabular-nums">
            {duration(step.ms)}
          </span>
        </div>
      </div>
      {open && (
        <div className="mt-2 flex flex-col gap-2" style={{ marginLeft: `${depth * 0.9}rem` }}>
          {step.input !== null && <Payload title="Input" value={step.input} />}
          {step.output !== null && <Payload title="Output" value={step.output} />}
        </div>
      )}
    </li>
  );
}
