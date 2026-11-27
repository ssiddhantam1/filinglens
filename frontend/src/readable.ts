/** Makes a model's Answer readable: some models write LaTeX, and 【1】 for a Citation. */
export function readable(text: string) {
  return (
    text
      // The server rewrites these once the Answer is finished; this covers the draft.
      .replace(/【(\d{1,3})[^】\n]*】/g, "[$1]")
      // \[…\], \(…\) and $$…$$. A single $ is money here, never mathematics. The closing
      // delimiter may still be on its way while the Answer is being written.
      .replace(/\\\[([\s\S]*?)(?:\\\]|$)/g, (_, body: string) => block(body))
      .replace(/\$\$([\s\S]*?)\$\$/g, (_, body: string) => block(body))
      .replace(/\\\(([\s\S]*?)(?:\\\)|$)/g, (_, body: string) => plain(body))
  );
}

const block = (body: string) =>
  // An escaped bracket around a number is a Citation, not a formula.
  /^\s*\d{1,3}\s*$/.test(body) ? `[${body.trim()}]` : `\n\n${plain(body)}\n\n`;

const SYMBOLS: Record<string, string> = {
  times: "×",
  div: "÷",
  cdot: "·",
  approx: "≈",
  pm: "±",
  le: "≤",
  leq: "≤",
  ge: "≥",
  geq: "≥",
  to: "→",
  rightarrow: "→",
  Rightarrow: "⇒",
  Delta: "Δ",
};

/** One formula as a line of ordinary text. Minus signs stay as written, as figures are matched. */
function plain(latex: string) {
  let text = latex
    .replace(/\\(?:text|textbf|textit|mathrm|mathbf|operatorname|boxed)\s*\{([^{}]*)\}/g, "$1")
    .replace(/\\([%$&#_])/g, "$1")
    .replace(/\\(?:left|right)(?![a-zA-Z])/g, "")
    .replace(/\\(?:[,;:! \\]|q?quad(?![a-zA-Z]))/g, " ");
  // Innermost first, so that a fraction inside a fraction comes out right.
  const fraction = /\\[dt]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}/;
  const term = (part: string) => (/\S\s*[+−–]|\S\s+-|[/×÷]/.test(part) ? `(${part})` : part);
  while (fraction.test(text)) {
    text = text.replace(fraction, (_, top: string, bottom: string) => {
      return `${term(top.trim())} / ${term(bottom.trim())}`;
    });
  }
  return (
    text
      .replace(/\\([a-zA-Z]+)/g, (command, name: string) => SYMBOLS[name] ?? command)
      .replace(/[{}]/g, "")
      .replace(/\s+/g, " ")
      // So that Markdown does not read a formula's own signs as formatting or a list.
      .replace(/[*_]/g, "\\$&")
      .replace(/^\s*([-+])\s/, "\\$1 ")
      .trim()
  );
}
