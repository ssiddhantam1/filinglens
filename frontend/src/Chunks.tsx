import { ExternalLink } from "lucide-react";
import { useEffect, useState } from "react";

import { type Chunk, type Filing, filingPageUrl, listChunks, listFilings } from "./api";
import { Badge } from "./components/ui/badge";
import { Card } from "./components/ui/card";
import { Input } from "./components/ui/input";
import { cn } from "./lib/utils";

const KINDS = { text: "Text", table: "Table" };

/** The pieces each Filing was split into, as they are searched. */
export function Chunks({ filingId }: { filingId?: string }) {
  const [filings, setFilings] = useState<Filing[]>();
  const [chosen, setChosen] = useState(filingId);
  const [error, setError] = useState("");

  useEffect(() => setChosen(filingId), [filingId]);

  useEffect(() => {
    listFilings().then(
      (listed) => {
        const ready = listed.filter((f) => f.status === "done");
        setFilings(ready);
        setChosen((current) => current ?? ready[0]?.id);
      },
      (reason: Error) => setError(reason.message),
    );
  }, []);

  const filing = filings?.find((f) => f.id === chosen);

  return (
    <div className="grid min-h-0 flex-1 grid-cols-1 grid-rows-[minmax(0,10rem)_minmax(0,1fr)] md:grid-cols-[17rem_minmax(0,1fr)] md:grid-rows-1">
      <div className="min-h-0 overflow-y-auto border-r border-border bg-sidebar p-3">
        {error && (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        )}
        {filings?.length === 0 && (
          <p className="px-2 text-sm text-muted-foreground">
            No Filing is ready yet. Its chunks appear here once it has been read.
          </p>
        )}
        <ul aria-label="Filings to inspect" className="flex flex-col gap-0.5">
          {filings?.map(({ id, name }) => (
            <li key={id}>
              <button
                aria-current={id === chosen}
                className={cn(
                  "w-full cursor-pointer rounded-lg px-2.5 py-2 text-left text-sm break-words outline-none hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring",
                  id === chosen && "bg-accent font-semibold text-primary hover:bg-accent",
                )}
                onClick={() => setChosen(id)}
              >
                {name}
              </button>
            </li>
          ))}
        </ul>
      </div>
      {/* A new Filing starts afresh, with its own search. */}
      {filing && <FilingChunks key={filing.id} filing={filing} />}
    </div>
  );
}

function FilingChunks({ filing }: { filing: Filing }) {
  const [chunks, setChunks] = useState<Chunk[]>();
  const [error, setError] = useState("");
  const [words, setWords] = useState("");
  const [kind, setKind] = useState("all");

  useEffect(() => {
    listChunks(filing.id).then(setChunks, (reason: Error) => setError(reason.message));
  }, [filing.id]);

  // Every word must appear, in any order.
  const wanted = words.toLowerCase().split(/\s+/).filter(Boolean);
  const matching = chunks?.filter(
    (chunk) =>
      (kind === "all" || chunk.kind === kind) &&
      wanted.every((word) => chunk.text.toLowerCase().includes(word)),
  );

  return (
    <section aria-label="Chunks" className="min-h-0 min-w-0 overflow-y-auto p-4 md:p-6">
      <div className="mx-auto flex max-w-4xl flex-col gap-3">
        <h2 className="text-lg font-semibold break-words">{filing.name}</h2>
        <div className="flex flex-wrap items-center gap-2">
          <Input
            type="search"
            aria-label="Search Chunks"
            placeholder="Search these chunks"
            value={words}
            onChange={(change) => setWords(change.target.value)}
            className="max-w-xs bg-card"
          />
          <select
            aria-label="Type"
            value={kind}
            onChange={(change) => setKind(change.target.value)}
            className="h-9 rounded-lg border border-border bg-card px-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring"
          >
            <option value="all">All types</option>
            <option value="text">Text</option>
            <option value="table">Table</option>
          </select>
          {chunks && matching && (
            <p className="text-sm text-muted-foreground">
              {matching.length} of {chunks.length} chunks
            </p>
          )}
        </div>
        {error && (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        )}
        {!chunks && !error && <p className="text-sm text-muted-foreground">Loading…</p>}
        {matching?.length === 0 && (
          <p className="text-sm text-muted-foreground">No chunk matches.</p>
        )}
        <ul aria-label="Chunks of this Filing" className="flex flex-col gap-3">
          {matching?.map((chunk) => (
            <li key={chunk.id}>
              <Card className="flex flex-col gap-2">
                <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                  <b className="text-sm text-foreground">Page {chunk.page}</b>
                  <Badge variant="muted">{KINDS[chunk.kind]}</Badge>
                  <span>about {chunk.tokens.toLocaleString("en-US")} tokens</span>
                  <a
                    href={filingPageUrl(filing.id, chunk.page)}
                    target="_blank"
                    rel="noreferrer"
                    className="ml-auto flex items-center gap-1 font-semibold text-primary hover:underline"
                  >
                    <ExternalLink aria-hidden className="size-3.5" /> Open page {chunk.page}
                  </a>
                </div>
                {/* Tables read better in a fixed-width face. */}
                <p
                  className={cn(
                    "text-sm break-words whitespace-pre-wrap",
                    chunk.kind === "table" && "font-mono text-xs",
                  )}
                >
                  {chunk.text}
                </p>
              </Card>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
