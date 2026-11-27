import Markdown, { type Components } from "react-markdown";
import remarkBreaks from "remark-breaks";
import remarkGfm from "remark-gfm";

import type { Checks } from "./api";
import { readable } from "./readable";

/** The part of a Markdown syntax tree that adding Citations needs. */
type Node = {
  type: string;
  value?: string;
  children?: Node[];
  data?: { hName: string; hProperties: Record<string, number | string> };
};

/** Turns each [n] that has Evidence into a `cite` element carrying n. */
function citations(markers: number[]) {
  return () => (tree: Node) => {
    const visit = (node: Node) => {
      node.children = node.children?.flatMap((child) => {
        if (child.type !== "text") {
          visit(child);
          return [child];
        }
        return child.value!.split(/(\[\d+\])/).map((part): Node => {
          const marker = Number(/^\[(\d+)\]$/.exec(part)?.[1]);
          return markers.includes(marker)
            ? {
                type: "citation",
                data: { hName: "cite", hProperties: { "data-marker": marker } },
                children: [],
              }
            : { type: "text", value: part };
        });
      });
    };
    visit(tree);
  };
}

type Figure = Checks["figures"][number];

const MARKS: Record<Figure["status"], string> = {
  verified: "Matches the cited evidence",
  calculated: "Calculated from verified figures",
  web: "From the web, not verified",
  unverified: "Unverified figure: not found in the cited evidence",
};

const escaped = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/**
 * Wraps each checked figure in a `mark` element carrying its status. The figures arrive in the
 * order the Answer writes them, so repeats of one text take their statuses in turn.
 */
function figureMarks(figures: Figure[]) {
  return () => (tree: Node) => {
    if (!figures.length) return;
    const waiting = new Map<string, Figure["status"][]>();
    for (const figure of figures) {
      const { status } = figure;
      const text = readable(figure.text); // as it is displayed
      waiting.set(text, [...(waiting.get(text) ?? []), status]);
    }
    // Longest first, and only whole figures: never the "5" inside "2015" or "1.5".
    const texts = [...waiting.keys()].sort((a, b) => b.length - a.length).map(escaped);
    const pattern = new RegExp(`(?<![\\w.,])(${texts.join("|")})(?![A-Za-z_\\d]|[.,]\\d)`);
    const visit = (node: Node) => {
      node.children = node.children?.flatMap((child) => {
        if (child.type !== "text") {
          visit(child);
          return [child];
        }
        return child.value!.split(pattern).map((part, i): Node => {
          const status = i % 2 ? waiting.get(part)?.shift() : undefined;
          return status
            ? {
                type: "figure",
                data: { hName: "mark", hProperties: { "data-status": status } },
                children: [{ type: "text", value: part }],
              }
            : { type: "text", value: part };
        });
      });
    };
    visit(tree);
  };
}

/**
 * An Answer's Markdown, with its Citations as buttons. The text comes from a model that has read
 * outside pages, so it can load no image and make no link.
 */
export function AnswerText({
  text,
  markers,
  figures = [],
  open,
  onCite,
}: {
  text: string;
  markers: number[];
  figures?: Figure[];
  open?: number;
  onCite: (marker: number) => void;
}) {
  const components: Components = {
    a: ({ children }) => <span>{children}</span>,
    img: () => null,
    mark: ({ node, children }) => {
      const status = node?.properties["data-status"] as Figure["status"];
      return (
        <mark data-status={status} title={MARKS[status]}>
          {children}
        </mark>
      );
    },
    cite: ({ node }) => {
      const marker = Number(node?.properties["data-marker"]);
      return (
        <button
          className="mx-0.5 inline-grid h-5 min-w-5 cursor-pointer place-items-center rounded-md bg-accent px-1 align-[2px] text-[11px] font-bold text-primary outline-none hover:ring-1 hover:ring-primary focus-visible:ring-2 focus-visible:ring-ring aria-expanded:bg-primary aria-expanded:text-primary-foreground"
          aria-label={`Citation ${marker}`}
          aria-expanded={open === marker}
          onClick={() => onCite(marker)}
        >
          {marker}
        </button>
      );
    },
  };
  return (
    <div className="answer leading-relaxed break-words">
      <Markdown
        remarkPlugins={[remarkGfm, remarkBreaks, citations(markers), figureMarks(figures)]}
        components={components}
      >
        {readable(text)}
      </Markdown>
    </div>
  );
}
