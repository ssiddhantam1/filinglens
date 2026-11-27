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

const ana = { id: "u1", email: "ana@example.com" };

type Filing = { id: string; name: string; status: string; job_id: string };

function server({ filings = [] as Filing[][], answer = "", upload = {} as object, status = 202 }) {
  let listed = 0;
  const fetch = vi.fn(async (url: string, init?: RequestInit) => {
    if (url === "/api/auth/me") return Response.json(ana);
    if (url === "/api/auth/logout") return new Response(null, { status: 204 });
    if (url === "/api/conversations") return Response.json([]);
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
  await userEvent.type(await screen.findByLabelText("Question"), question);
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
      await screen.findByLabelText("Upload a Filing (PDF)"),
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
      await screen.findByLabelText("Upload a Filing (PDF)"),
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
  const checked = { figures: [], unsupported: [], uncited: false, skipped: [] };
  const answer =
    event("step", { step: "search", message: "Searching your Filings" }) +
    event("step", { step: "write", message: "Writing the answer from 3 pieces of evidence" }) +
    event("generating", { delta: "Hardware sales were 1,450 [2]." }) +
    event("done", {
      answer_id: "a1",
      content: "Hardware sales were 1,450 [2].",
      citations: [{ marker: 2, evidence }],
      ...checked,
    });

  function finished(content: string, found: object, checks: object = {}) {
    return event("done", {
      answer_id: "a1",
      content,
      citations: [{ marker: 1, evidence: found }],
      ...checked,
      ...checks,
    });
  }

  it("shows the Answer with its steps in a collapsible list", async () => {
    server({ answer });
    render(<App />);

    await ask("What were hardware sales?");

    expect(await screen.findByText(/Hardware sales were 1,450/)).toBeInTheDocument();
    const steps = screen.getByRole("group", { name: "Steps" });
    expect(within(steps).getByText("Searching your Filings")).toBeInTheDocument();
    expect(
      within(steps).getByText("Writing the answer from 3 pieces of evidence"),
    ).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Checks" })).not.toBeInTheDocument();
  });

  it("replaces the draft when the Answer is rewritten", async () => {
    server({
      answer:
        event("generating", { delta: "Old draft." }) +
        event("generating", { delta: "", restart: true }) +
        event("generating", { delta: "New draft." }),
    });
    render(<App />);

    await ask("Anything?");

    expect(await screen.findByText("New draft.")).toBeInTheDocument();
    expect(screen.queryByText(/Old draft/)).not.toBeInTheDocument();
  });

  it("flags figures and claims that were not confirmed", async () => {
    server({
      answer: finished("Sales were 1,540 and $9 billion [1].", evidence, {
        figures: [
          { text: "1,540", status: "unverified" },
          { text: "$9 billion", status: "web" },
          { text: "1,450", status: "verified" },
        ],
        unsupported: ["Tariffs caused it."],
        uncited: true,
        skipped: ["web"],
      }),
    });
    render(<App />);

    await ask("Sales?");

    const flags = await screen.findByRole("list", { name: "Checks" });
    expect(
      within(flags)
        .getAllByRole("listitem")
        .map((li) => li.textContent),
    ).toEqual([
      "Unverified figure: 1,540",
      "From the web, not verified: $9 billion",
      "Not supported by the evidence: Tariffs caused it.",
      "The answer cites no evidence.",
      "The web could not be searched.",
    ]);
  });

  it("links web Evidence to its page and says it is not verified", async () => {
    const web = {
      kind: "web",
      text: "News: sales rose.",
      location: { url: "https://example.com/a", title: "News" },
    };
    server({ answer: finished("Sales rose [1].", web) });
    render(<App />);
    await ask("Sales?");

    await userEvent.click(await screen.findByRole("button", { name: "Citation 1" }));

    const shown = screen.getByRole("complementary", { name: "Evidence 1" });
    expect(shown).toHaveTextContent("not verified");
    expect(within(shown).getByRole("link", { name: "News" })).toHaveAttribute(
      "href",
      "https://example.com/a",
    );
  });

  it("never links an address that is not a web page", async () => {
    const web = {
      kind: "web",
      text: "x",
      location: { url: "javascript:alert(1)", title: "Bad" },
    };
    server({ answer: finished("Sales rose [1].", web) });
    render(<App />);
    await ask("Sales?");

    await userEvent.click(await screen.findByRole("button", { name: "Citation 1" }));

    expect(screen.queryByRole("link", { name: "Bad" })).not.toBeInTheDocument();
  });

  it("shows the query and filing behind a row of financial data", async () => {
    const row = {
      kind: "query_row",
      text: "company: ACME | value: 5",
      location: {
        dataset: "SEC Financial Statement Data Sets",
        query: "SELECT 5",
        row: 1,
        url: "https://www.sec.gov/Archives/edgar/data/1/2/",
      },
    };
    server({ answer: finished("It was 5 [1].", row) });
    render(<App />);
    await ask("Value?");

    await userEvent.click(await screen.findByRole("button", { name: "Citation 1" }));

    const shown = screen.getByRole("complementary", { name: "Evidence 1" });
    expect(shown).toHaveTextContent("SELECT 5");
    expect(within(shown).getByRole("link", { name: "the filing on sec.gov" })).toBeInTheDocument();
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
    const searching = event("step", { step: "search", message: "Searching" });
    server({ answer: searching + event("error", { message: "Budget used up." }) });
    render(<App />);

    await ask("Anything?");

    expect(await screen.findByRole("alert")).toHaveTextContent("Budget used up.");
    expect(screen.getByRole("button", { name: "Ask" })).toBeInTheDocument();
  });

  it("offers to ask again when the models are rate limited", async () => {
    const message = "The AI models are rate limited right now. Please try again later.";
    const fetch = server({ answer: event("error", { message }) });
    render(<App />);
    await ask("Sales?");
    expect(await screen.findByRole("alert")).toHaveTextContent("Free model limit reached");

    await userEvent.click(screen.getByRole("button", { name: "Try again" }));

    await vi.waitFor(() => {
      const asked = fetch.mock.calls.filter(([url]) => url === "/api/questions");
      expect(asked.map(([, init]) => JSON.parse(init!.body as string).question)).toEqual([
        "Sales?",
        "Sales?",
      ]);
    });
  });

  it("closes the Evidence on request", async () => {
    server({ answer });
    render(<App />);
    await ask("What were hardware sales?");
    await userEvent.click(await screen.findByRole("button", { name: "Citation 2" }));

    await userEvent.click(screen.getByRole("button", { name: "Close evidence" }));

    expect(screen.queryByRole("complementary", { name: "Evidence 2" })).not.toBeInTheDocument();
  });

  it.each([
    ["folds the cited text away under a Filing page", true, false],
    ["shows the cited text where there is no page viewer", false, true],
  ])("%s", async (_, wide, open) => {
    vi.stubGlobal("matchMedia", () => ({ matches: wide }));
    server({ answer });
    render(<App />);
    await ask("What were hardware sales?");

    await userEvent.click(await screen.findByRole("button", { name: "Citation 2" }));

    const text = screen.getByRole("complementary", { name: "Evidence 2" });
    const folded = text.querySelector("details")!;
    expect(folded.open).toBe(open);
    await userEvent.click(within(text).getByText("Cited evidence"));
    expect(folded.open).toBe(!open);
  });

  it("shows one source for Citations of the same page, and counts calculated figures", async () => {
    server({
      answer: event("done", {
        answer_id: "a1",
        content: "Sales were 1,450 [1], up 5% [2].",
        citations: [
          { marker: 1, evidence },
          { marker: 2, evidence },
        ],
        ...checked,
        figures: [{ text: "5%", status: "calculated" }],
      }),
    });
    render(<App />);
    await ask("Sales?");

    const sources = await screen.findByRole("list", { name: "Sources" });

    expect(within(sources).getByRole("button")).toHaveAccessibleName("Show source 1, 2");
    expect(screen.getByText("1 figure calculated")).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Checks" })).not.toBeInTheDocument();
  });

  it("copies a finished Answer as plain text with its Citation numbers", async () => {
    const user = userEvent.setup();
    server({
      answer: finished(
        "## Sales\n\n**Sales** were *about* 1,540 [1].\n\n* Up \\(2 \\times 5\\)%",
        evidence,
        { figures: [{ text: "1,540", status: "unverified" }] },
      ),
    });
    render(<App />);
    await user.type(await screen.findByLabelText("Question"), "Sales?");
    await user.click(screen.getByRole("button", { name: "Ask" }));

    await user.click(await screen.findByRole("button", { name: "Copy answer" }));

    expect(await navigator.clipboard.readText()).toBe(
      "Sales\n\nSales were about 1,540 [1].\n\n- Up 2 × 5%",
    );
    expect(screen.getByRole("status")).toHaveTextContent("Copied");
  });

  it("sets web searches apart in the steps", async () => {
    server({
      answer:
        event("step", { step: "search", message: "Searching your Filings and the web" }) +
        event("step", { step: "grade", message: "Checking whether the evidence is enough" }) +
        event("step", { step: "web", message: "Searching the web" }),
    });
    render(<App />);
    await ask("Anything?");

    const steps = await screen.findByRole("group", { name: "Steps" });

    await vi.waitFor(() =>
      expect(
        within(steps)
          .getAllByRole("listitem")
          .map((li) => li.dataset.source),
      ).toEqual(["web", undefined, "web"]),
    );
  });

  it("suggests a Question only when its sample Filing is ready", async () => {
    const sample = { id: "f1", name: "ETR-2017-page_26.pdf", job_id: "j1", status: "done" };
    const fetch = server({ filings: [[sample]], answer });
    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: /Wholesale Commodities/ }));

    expect(await screen.findByText(/Hardware sales were 1,450/)).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledWith("/api/questions", expect.anything());
    expect(screen.queryByRole("button", { name: /rider revenue/ })).not.toBeInTheDocument();
  });

  it("reports a stream that ends early", async () => {
    server({ answer: event("step", { step: "search", message: "Searching" }) });
    render(<App />);

    await ask("Anything?");

    expect(await screen.findByRole("alert")).toHaveTextContent("stopped before finishing");
  });
});
