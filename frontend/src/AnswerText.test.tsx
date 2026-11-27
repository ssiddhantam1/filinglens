import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { AnswerText } from "./AnswerText";

function shown(text: string, markers: number[] = [], onCite = vi.fn()) {
  const view = render(<AnswerText text={text} markers={markers} onCite={onCite} />);
  return { ...view, onCite };
}

describe("Answer text", () => {
  it("renders bold, lists and tables instead of their symbols", () => {
    const { container } = shown(
      "**Net sales** rose.\n\n- Hardware\n- Software\n\n| Year | Sales |\n|---|---|\n| 2019 | 5 |",
    );

    expect(screen.getByText("Net sales").tagName).toBe("STRONG");
    expect(screen.getAllByRole("listitem")).toHaveLength(2);
    expect(screen.getByRole("table")).toHaveTextContent("2019");
    expect(container.textContent).not.toContain("**");
    expect(container.textContent).not.toContain("|");
  });

  it("makes each Citation a button, also inside bold text, lists and tables", async () => {
    const { onCite } = shown(
      "**Sales were 5 [1].**\n\n- Hardware [2][1]\n\n| Sales |\n|---|\n| 5 [2] |",
      [1, 2],
    );

    expect(screen.getAllByRole("button", { name: "Citation 1" })).toHaveLength(2);
    expect(screen.getAllByRole("button", { name: "Citation 2" })).toHaveLength(2);
    await userEvent.click(
      within(screen.getByRole("table")).getByRole("button", { name: "Citation 2" }),
    );
    expect(onCite).toHaveBeenCalledWith(2);
  });

  it("leaves a marker with no Evidence as plain text", () => {
    const { container } = shown("Draft [3].", [1]);

    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(container).toHaveTextContent("Draft [3].");
  });

  it("keeps the line breaks of plain text", () => {
    const { container } = shown("First line\nSecond line");

    expect(container.querySelector("br")).toBeInTheDocument();
  });

  it("never loads or links anything the model names", () => {
    const { container } = shown(
      "![x](https://evil.example/p.png) [read this](https://evil.example/a) " +
        "https://evil.example/b <img src=x onerror=alert(1)> [cite](#1)",
      [1],
    );

    expect(container.querySelector("img, a, iframe, script")).toBeNull();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(container).toHaveTextContent("read this");
  });

  it("marks each checked figure with its status, and only whole figures", () => {
    const { container } = render(
      <AnswerText
        text="In 2015 sales were $5 million [1], up 5% from **$5 million** and 1.5 before."
        markers={[1]}
        figures={[
          { text: "$5 million", status: "verified" },
          { text: "5%", status: "unverified" },
          { text: "$5 million", status: "web" },
        ]}
        onCite={vi.fn()}
      />,
    );

    expect(
      [...container.querySelectorAll("mark")].map((m) => [m.textContent, m.dataset.status]),
    ).toEqual([
      ["$5 million", "verified"],
      ["5%", "unverified"],
      ["$5 million", "web"],
    ]);
  });

  it("writes a model's LaTeX as plain arithmetic, with its figures still marked", () => {
    const { container } = render(
      <AnswerText
        text={String.raw`The change is:

\[
\frac{\$1,542\text{ million} - \$1,666\text{ million}}{1,666\text{ million}} \times 100 \approx -7.4\%
\]

Inline \(3.9 \div 21.7\) too.`}
        markers={[]}
        figures={[{ text: "-7.4", status: "unverified" }]}
        onCite={vi.fn()}
      />,
    );

    expect(container).toHaveTextContent(
      "($1,542 million - $1,666 million) / 1,666 million × 100 ≈ -7.4%",
    );
    expect(container).toHaveTextContent("Inline 3.9 ÷ 21.7 too.");
    expect(container.textContent).not.toMatch(/\\|\{|frac/);
    expect(container.querySelector("mark")).toHaveTextContent("-7.4");
  });

  it("leaves money alone and reads an unfinished formula", () => {
    const { container } = shown(String.raw`From $5 to $9. Then \[ 9 \times 2`);

    expect(container).toHaveTextContent("From $5 to $9. Then");
    expect(container).toHaveTextContent("9 × 2");
  });

  it("turns 【n】 into a Citation, also in a draft", () => {
    shown("Sales rose【2†L1-L3】.", [2]);

    expect(screen.getByRole("button", { name: "Citation 2" })).toBeInTheDocument();
  });
});
