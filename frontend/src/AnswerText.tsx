import Markdown, { type Components } from "react-markdown";
import remarkBreaks from "remark-breaks";
import remarkGfm from "remark-gfm";

/** The part of a Markdown syntax tree that adding Citations needs. */
type Node = {
  type: string;
  value?: string;
  children?: Node[];
  data?: { hName: string; hProperties: Record<string, number> };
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

/**
 * An Answer's Markdown, with its Citations as buttons. The text comes from a model that has read
 * outside pages, so it can load no image and make no link.
 */
export function AnswerText({
  text,
  markers,
  open,
  onCite,
}: {
  text: string;
  markers: number[];
  open?: number;
  onCite: (marker: number) => void;
}) {
  const components: Components = {
    a: ({ children }) => <span>{children}</span>,
    img: () => null,
    cite: ({ node }) => {
      const marker = Number(node?.properties["data-marker"]);
      return (
        <button
          className="mx-0.5 cursor-pointer rounded-full border border-primary px-1.5 align-super text-xs font-normal text-primary outline-none hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring aria-expanded:bg-primary aria-expanded:text-primary-foreground"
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
        remarkPlugins={[remarkGfm, remarkBreaks, citations(markers)]}
        components={components}
      >
        {text}
      </Markdown>
    </div>
  );
}
