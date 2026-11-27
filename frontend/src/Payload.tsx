import { Check, Copy } from "lucide-react";
import { useState } from "react";

import { Button } from "./components/ui/button";

export function CopyText({ text, label = "Copy" }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <Button
      variant="ghost"
      size="sm"
      onClick={() => {
        // The clipboard is refused over plain http from another computer.
        navigator.clipboard?.writeText(text).then(() => setCopied(true));
      }}
    >
      {copied ? <Check aria-hidden /> : <Copy aria-hidden />} {copied ? "Copied" : label}
    </Button>
  );
}

/** A step's input or output, laid out for reading, or as the JSON that was kept. */
export function Payload({ title, value }: { title: string; value: unknown }) {
  const [raw, setRaw] = useState(false);
  const json = JSON.stringify(value, null, 2);

  return (
    <section aria-label={title} className="min-w-0 rounded-lg border border-border">
      <div className="flex flex-wrap items-center gap-1 border-b border-border bg-muted px-3 py-1">
        <h3 className="mr-auto text-xs font-bold uppercase">{title}</h3>
        <Button variant="ghost" size="sm" aria-pressed={raw} onClick={() => setRaw(!raw)}>
          {raw ? "Pretty view" : "Raw JSON"}
        </Button>
        <CopyText text={json} />
      </div>
      <div className="max-h-96 overflow-auto p-3">
        {raw ? (
          <pre className="text-xs break-words whitespace-pre-wrap">{json}</pre>
        ) : (
          <Value value={value} />
        )}
      </div>
    </section>
  );
}

type Row = Record<string, unknown>;

const isRow = (value: unknown): value is Row =>
  typeof value === "object" && value !== null && !Array.isArray(value);

const isPlain = (value: unknown) => typeof value !== "object" || value === null;

/** Objects as named parts, lists of alike rows as tables, text as it was written. */
function Value({ value }: { value: unknown }) {
  if (value === null || value === "") return <span className="text-muted-foreground">none</span>;
  if (isPlain(value)) {
    return <span className="break-words whitespace-pre-wrap">{String(value)}</span>;
  }
  if (Array.isArray(value)) {
    if (value.length === 0) return <span className="text-muted-foreground">none</span>;
    if (value.every((item) => isRow(item) && Object.values(item).every(isPlain))) {
      return <Table rows={value as Row[]} />;
    }
    return (
      <ol className="flex flex-col gap-2">
        {value.map((item, i) => (
          <li key={i} className="border-l-2 border-border pl-2">
            <Value value={item} />
          </li>
        ))}
      </ol>
    );
  }
  return (
    <dl className="flex flex-col gap-2">
      {Object.entries(value as Row).map(([key, item]) => (
        <div key={key} className="min-w-0">
          <dt className="text-xs font-semibold text-muted-foreground">{key}</dt>
          <dd>
            <Value value={item} />
          </dd>
        </div>
      ))}
    </dl>
  );
}

function Table({ rows }: { rows: Row[] }) {
  // A chat message reads better as a block than as a row with one very long cell.
  if (rows.every((row) => "role" in row && "content" in row)) {
    return (
      <ol className="flex flex-col gap-2">
        {rows.map((row, i) => (
          <li key={i} className="border-l-2 border-border pl-2">
            <p className="text-xs font-semibold text-muted-foreground">{String(row.role)}</p>
            <Value value={row.content} />
          </li>
        ))}
      </ol>
    );
  }
  const columns = [...new Set(rows.flatMap(Object.keys))];
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-xs">
        <thead>
          <tr>
            {columns.map((column) => (
              <th key={column} className="border border-border bg-muted px-2 py-1 font-semibold">
                {column}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i}>
              {columns.map((column) => (
                <td key={column} className="border border-border px-2 py-1 align-top tabular-nums">
                  {String(row[column] ?? "")}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
