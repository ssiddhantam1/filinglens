import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { App } from "./App";

const evidence = {
  kind: "table_row",
  text: "Net sales (in millions) | Segment: Hardware | 2019: 1,450",
  location: { filing_id: "f1", filing_name: "acme.pdf", page: 9, row: "Hardware" },
};

function event(type: string, data: object) {
  return `event: ${type}\ndata: ${JSON.stringify(data)}\n\n`;
}

/** A response body that arrives in awkward pieces, as a network stream may. */
function streamed(text: string) {
  const bytes = new TextEncoder().encode(text);
  return new Response(
    new ReadableStream({
      start(controller) {
        for (let i = 0; i < bytes.length; i += 7) controller.enqueue(bytes.slice(i, i + 7));
        controller.close();
      },
    }),
  );
}

type Filing = { id: string; name: string; status: string; job_id: string };

function server({ filings = [] as Filing[][], answer = "", upload = {} as object, status = 202 }) {
  let listed = 0;
  const fetch = vi.fn(async (url: string, init?: RequestInit) => {
    if (url === "/api/filings" && init?.method === "POST") {
      return Response.json(upload, { status });
    }
    if (url === "/api/filings") {
      return Response.json(filings[Math.min(listed++, filings.length - 1)] ?? []);
    }
    if (url.startsWith("/api/jobs/")) {
      return Response.json({ error: "The PDF is encrypted." });
    }
    return streamed(answer);
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

async function ask(question: string) {
  await userEvent.type(screen.getByLabelText("Question"), question);
  await userEvent.click(screen.getByRole("button", { name: "Ask" }));
}

describe("Filings", () => {
  it("uploads a Filing and follows its job until done", async () => {
    const filing = { id: "f1", name: "acme.pdf", job_id: "j1" };
    const fetch = server({
      filings: [[], [{ ...filing, status: "running" }], [{ ...filing, status: "done" }]],
    });
    render(<App pollMs={10} />);

    await userEvent.upload(
      screen.getByLabelText("Upload a Filing (PDF)"),
      new File(["%PDF-"], "acme.pdf", { type: "application/pdf" }),
    );

    expect(await screen.findByText("Ready")).toBeInTheDocument();
    expect(screen.getByText("acme.pdf")).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledWith("/api/filings", expect.objectContaining({ method: "POST" }));
  });

  it("says why an upload was refused", async () => {
    server({ upload: { detail: "This Filing has already been uploaded." }, status: 409 });
    render(<App />);

    await userEvent.upload(
      screen.getByLabelText("Upload a Filing (PDF)"),
      new File(["%PDF-"], "acme.pdf", { type: "application/pdf" }),
    );

    expect(await screen.findByRole("alert")).toHaveTextContent("already been uploaded");
  });

  it("shows why a job failed", async () => {
    server({ filings: [[{ id: "f1", name: "acme.pdf", job_id: "j1", status: "failed" }]] });
    render(<App />);

    expect(await screen.findByText(/The PDF is encrypted/)).toBeInTheDocument();
  });
});

describe("Questions", () => {
  const answer =
    event("retrieving", {}) +
    event("generating", { delta: "", evidence_count: 3 }) +
    event("generating", { delta: "Hardware sales were 1,450 [2]." }) +
    event("done", {
      answer_id: "a1",
      content: "Hardware sales were 1,450 [2].",
      citations: [{ marker: 2, evidence }],
    });

  it("shows the Answer with its steps in a collapsible list", async () => {
    server({ answer });
    render(<App />);

    await ask("What were hardware sales?");

    expect(await screen.findByText(/Hardware sales were 1,450/)).toBeInTheDocument();
    const steps = screen.getByRole("group", { name: "Steps" });
    expect(within(steps).getByText("Searched your Filings")).toBeInTheDocument();
    expect(
      within(steps).getByText("Wrote the answer from 3 pieces of evidence"),
    ).toBeInTheDocument();
  });

  it("opens a Citation's Evidence and page when clicked", async () => {
    server({ answer });
    render(<App />);
    await ask("What were hardware sales?");

    await userEvent.click(await screen.findByRole("button", { name: "Citation 2" }));

    const shown = screen.getByRole("complementary", { name: "Evidence 2" });
    expect(shown).toHaveTextContent("2019: 1,450");
    expect(within(shown).getByRole("link", { name: "acme.pdf, page 9" })).toHaveAttribute(
      "href",
      "/api/filings/f1/file#page=9",
    );
  });

  it("reports an error sent in the stream", async () => {
    server({ answer: event("retrieving", {}) + event("error", { message: "Budget used up." }) });
    render(<App />);

    await ask("Anything?");

    expect(await screen.findByRole("alert")).toHaveTextContent("Budget used up.");
    expect(screen.getByRole("button", { name: "Ask" })).toBeInTheDocument();
  });

  it("reports a stream that ends early", async () => {
    server({ answer: event("retrieving", {}) });
    render(<App />);

    await ask("Anything?");

    expect(await screen.findByRole("alert")).toHaveTextContent("stopped before finishing");
  });
});
