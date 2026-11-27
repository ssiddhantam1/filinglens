import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { App } from "./App";

const filing = (id: string, name: string, status = "done") => ({
  id,
  name,
  status,
  job_id: `j${id}`,
});

const chunks = [
  { id: "k1", kind: "text", text: "Net revenue rose on higher usage.", page: 1, tokens: 9 },
  { id: "k2", kind: "table", text: "| 2011 net revenue | $4,904 |", page: 2, tokens: 8 },
];

function server({ filings = [filing("f1", "acme.pdf"), filing("f2", "other.pdf")] }) {
  const fetch = vi.fn(async (url: string) => {
    if (url === "/api/auth/me") return Response.json({ id: "u1", email: "ana@example.com" });
    if (url === "/api/filings") return Response.json(filings);
    if (url === "/api/conversations") return Response.json([]);
    if (url === "/api/filings/f1/chunks") return Response.json(chunks);
    if (url === "/api/filings/f2/chunks") {
      return Response.json([{ ...chunks[0], id: "k3", text: "The other Filing." }]);
    }
    return Response.json({ detail: "No such Filing." }, { status: 404 });
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

const openChunks = async () =>
  userEvent.click(await screen.findByRole("button", { name: "Chunks" }));

const shown = async () =>
  within(await screen.findByRole("list", { name: "Chunks of this Filing" })).getAllByRole(
    "listitem",
  );

describe("Chunks", () => {
  it("shows each Chunk of the first Filing with its page, type, size, text and page link", async () => {
    server({});
    render(<App />);

    await openChunks();

    const [text, table] = await shown();
    expect(text).toHaveTextContent("Page 1");
    expect(text).toHaveTextContent("Text");
    expect(text).toHaveTextContent("about 9 tokens");
    expect(text).toHaveTextContent("Net revenue rose on higher usage.");
    expect(table).toHaveTextContent("Table");
    expect(within(table).getByRole("link", { name: "Open page 2" })).toHaveAttribute(
      "href",
      "/api/filings/f1/file#page=2",
    );
  });

  it("shows another Filing's Chunks when it is chosen", async () => {
    server({});
    render(<App />);
    await openChunks();

    await userEvent.click(
      within(await screen.findByRole("list", { name: "Filings to inspect" })).getByRole("button", {
        name: "other.pdf",
      }),
    );

    expect(await screen.findByText("The other Filing.")).toBeInTheDocument();
  });

  it("narrows the Chunks by words and by type", async () => {
    server({});
    render(<App />);
    await openChunks();
    await shown();

    await userEvent.type(screen.getByRole("searchbox", { name: "Search Chunks" }), "NET revenue");
    expect(await shown()).toHaveLength(2);
    await userEvent.selectOptions(screen.getByRole("combobox", { name: "Type" }), "table");

    expect(await shown()).toHaveLength(1);
    expect(screen.getByText("1 of 2 chunks")).toBeInTheDocument();
    await userEvent.type(screen.getByRole("searchbox", { name: "Search Chunks" }), " zebra");
    expect(screen.getByText("No chunk matches.")).toBeInTheDocument();
  });

  it("opens a Filing's Chunks from the Filings panel", async () => {
    server({});
    render(<App />);

    await userEvent.click(
      await screen.findByRole("button", { name: "View chunks of other.pdf", hidden: true }),
    );

    expect(await screen.findByText("The other Filing.")).toBeInTheDocument();
  });

  it("says when no Filing is ready", async () => {
    server({ filings: [filing("f1", "acme.pdf", "running")] });
    render(<App />);

    await openChunks();

    expect(await screen.findByText(/No Filing is ready yet/)).toBeInTheDocument();
  });
});
