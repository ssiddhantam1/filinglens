import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { App } from "./App";

const summary = (trace_id: string, question: string, extra: object = {}) => ({
  trace_id,
  answer_id: "x" + trace_id,
  error: null,
  question,
  asked_at: "2026-11-27T12:00:00Z",
  ms: 4200,
  tokens: 1830,
  errors: 0,
  ...extra,
});

const step = (id: string, name: string, extra: object = {}) => ({
  id,
  parent_id: "root",
  name,
  kind: "CHAIN",
  started_ms: 0,
  ms: 100,
  model: null,
  prompt_tokens: null,
  completion_tokens: null,
  evidence: null,
  detail: null,
  input: null,
  output: null,
  error: null,
  ...extra,
});

const steps = [
  step("root", "answer", { parent_id: null, ms: 4200 }),
  step("t", "table query", {
    kind: "TOOL",
    started_ms: 1000,
    ms: 800,
    evidence: 2,
    detail: "SELECT value FROM facts",
    input: { question: "What was revenue?" },
    output: {
      ranked: [
        { rank: 1, score: 0.91, filing: "acme.pdf", page: 3 },
        { rank: 2, score: 0.4, filing: "other.pdf", page: 7 },
      ],
    },
  }),
  step("w", "write", { started_ms: 2100, ms: 2100 }),
  step("m", "chat openai/gpt-oss-120b", {
    parent_id: "w",
    kind: "LLM",
    started_ms: 2100,
    ms: 2000,
    model: "openai/gpt-oss-120b",
    prompt_tokens: 1500,
    completion_tokens: 330,
    error: "Groq refused (status 500).",
  }),
];

const saved = {
  id: "c1",
  title: "Older question?",
  answers: [
    {
      id: "a1",
      trace_id: "a1",
      question: "Older question?",
      content: "Noted.",
      citations: [],
      figures: [],
      unsupported: [],
      uncited: false,
      skipped: [],
    },
  ],
};

function server({ traces = [summary("a2", "Newer question?"), summary("a1", "Older question?")] }) {
  const fetch = vi.fn(async (url: string) => {
    if (url === "/api/auth/me") return Response.json({ id: "u1", email: "ana@example.com" });
    if (url === "/api/filings") return Response.json([]);
    if (url === "/api/conversations") return Response.json([{ id: "c1", title: saved.title }]);
    if (url === "/api/conversations/c1") return Response.json(saved);
    if (url === "/api/traces") return Response.json(traces);
    if (url === "/api/traces/gone") {
      return Response.json({ detail: "No trace was kept for this Answer." }, { status: 404 });
    }
    const found = traces.find((t) => url === `/api/traces/${t.trace_id}`);
    return Response.json({ ...found, steps });
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

const openTraces = async () =>
  userEvent.click(await screen.findByRole("button", { name: "Traces" }));

describe("Traces", () => {
  it("lists recent Questions and shows the newest one's steps", async () => {
    server({});
    render(<App />);

    await openTraces();

    const list = await screen.findByRole("list", { name: "Recent questions" });
    expect(within(list).getAllByRole("button")).toHaveLength(2);
    expect(within(list).getAllByRole("button")[0]).toHaveTextContent("Newer question?");
    expect(within(list).getAllByRole("button")[0]).toHaveTextContent("4.2 s");
    const timeline = await screen.findByRole("list", { name: "Steps" });
    expect(within(timeline).getAllByRole("listitem")).toHaveLength(4);
  });

  it("shows each step's time, model, tokens, evidence, query and error", async () => {
    server({});
    render(<App />);

    await openTraces();

    const rows = within(await screen.findByRole("list", { name: "Steps" })).getAllByRole(
      "listitem",
    );
    expect(rows[1]).toHaveTextContent("SQL query");
    expect(rows[1]).toHaveTextContent("800 ms");
    expect(rows[1]).toHaveTextContent("2 pieces of evidence");
    expect(rows[1]).toHaveTextContent("SELECT value FROM facts");
    expect(rows[3]).toHaveTextContent("openai/gpt-oss-120b");
    expect(rows[3]).toHaveTextContent("1,500 in, 330 out");
    expect(rows[3]).toHaveTextContent("Groq refused (status 500).");
    expect(screen.getByText("a2")).toBeInTheDocument(); // the trace id
    expect(within(rows[1]).getByTestId("bar")).toHaveStyle({ left: "23.8095%", width: "19.0476%" });
  });

  it("opens another Question's trace", async () => {
    const fetch = server({});
    render(<App />);
    await openTraces();

    await userEvent.click(await screen.findByRole("button", { name: /Older question/ }));

    expect(await screen.findByRole("heading", { name: "Older question?" })).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledWith("/api/traces/a1");
  });

  it("goes from an Answer to its trace, and back to the same Conversation", async () => {
    server({});
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Older question?" }));

    await userEvent.click(await screen.findByRole("button", { name: "View trace" }));

    expect(await screen.findByRole("heading", { name: "Older question?" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Research" }));
    expect(screen.getByText("Noted.")).toBeVisible();
    expect(screen.queryByRole("list", { name: "Recent questions" })).not.toBeInTheDocument();
  });

  it("says when there are none yet", async () => {
    server({ traces: [] });
    render(<App />);

    await openTraces();

    expect(await screen.findByText(/No traces yet/)).toBeInTheDocument();
  });

  it("says when no trace was kept", async () => {
    server({ traces: [summary("gone", "Before tracing?")] });
    render(<App />);

    await openTraces();

    expect(await screen.findByRole("alert")).toHaveTextContent("No trace was kept");
  });

  const openStep = async (title: string) => {
    server({});
    render(<App />);
    await openTraces();
    const row = within(await screen.findByRole("list", { name: "Steps" }))
      .getByText(title)
      .closest("li")!;
    await userEvent.click(within(row).getByRole("button", { name: `Show ${title}` }));
    return row;
  };

  it("opens a step to show its input, and its ranked output as a table", async () => {
    const row = await openStep("SQL query");

    const input = within(row).getByRole("region", { name: "Input" });
    expect(input).toHaveTextContent("What was revenue?");
    const table = within(within(row).getByRole("region", { name: "Output" })).getByRole("table");
    const rows = within(table).getAllByRole("row");
    expect(rows[0]).toHaveTextContent("rankscorefilingpage");
    expect(rows[1]).toHaveTextContent("10.91acme.pdf3");
  });

  it("switches to raw JSON and copies it", async () => {
    const user = userEvent.setup();
    const copy = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue();
    const row = await openStep("SQL query");
    const input = within(row).getByRole("region", { name: "Input" });

    await user.click(within(input).getByRole("button", { name: "Raw JSON" }));

    const raw = JSON.stringify({ question: "What was revenue?" }, null, 2);
    expect(input.querySelector("pre")!.textContent).toBe(raw);
    await user.click(within(input).getByRole("button", { name: "Copy" }));
    expect(copy).toHaveBeenCalledWith(raw);
  });

  it("marks a Question that got no Answer", async () => {
    server({ traces: [summary("a3", "Failed question?", { answer_id: null, error: "Busy." })] });
    render(<App />);

    await openTraces();

    expect(await screen.findByRole("button", { name: /Failed question/ })).toHaveTextContent(
      "Not answered",
    );
    expect(await screen.findByRole("alert")).toHaveTextContent("Busy.");
  });

  it("goes from an error to the failed run's trace", async () => {
    const fetch = server({ traces: [summary("a3", "Failed question?", { error: "Busy." })] });
    render(<App />);
    const inner = fetch.getMockImplementation()!;
    fetch.mockImplementation(async (url: string) =>
      url === "/api/questions"
        ? new Response('event: error\ndata: {"message": "Busy.", "trace_id": "a3"}\n\n')
        : inner(url),
    );
    await userEvent.type(await screen.findByLabelText("Question"), "Failed question?");
    await userEvent.click(screen.getByRole("button", { name: "Ask" }));

    expect(await screen.findByText(/Trace a3/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "View trace" }));

    expect(await screen.findByRole("heading", { name: "Failed question?" })).toBeInTheDocument();
  });
});
