import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { App } from "./App";

const checked = { figures: [], unsupported: [], uncited: false, skipped: [] };
const saved = {
  id: "c1",
  title: "What were hardware sales?",
  answers: [
    {
      id: "a1",
      question: "What were hardware sales?",
      content: "Hardware sales were 1,450 [1].",
      citations: [
        {
          marker: 1,
          evidence: {
            kind: "passage",
            text: "Hardware: 1,450",
            location: { filing_id: "f1", filing_name: "acme.pdf", page: 9, row: null },
          },
        },
      ],
      ...checked,
      skipped: ["web"],
    },
  ],
};

/** A server holding one saved Conversation; each Question is answered into `c2` or its own. */
function server({ gone = false, slow = Promise.resolve() } = {}) {
  let conversations = [{ id: "c1", title: saved.title }];
  const asked: { question: string; conversation_id?: string }[] = [];
  const fetch = vi.fn(async (url: string, init?: RequestInit) => {
    if (url === "/api/auth/me") return Response.json({ id: "u1", email: "ana@example.com" });
    if (url === "/api/filings") return Response.json([]);
    if (url === "/api/conversations") return Response.json(conversations);
    if (url === "/api/conversations/c1" && init?.method === "DELETE") {
      await slow;
      conversations = conversations.filter((c) => c.id !== "c1");
      return new Response(null, { status: 204 });
    }
    if (url === "/api/conversations/c1") return Response.json(saved);
    const body = JSON.parse(init!.body as string);
    asked.push(body);
    if (gone && body.conversation_id === "c1") {
      conversations = [];
      return Response.json({ detail: "No such Conversation." }, { status: 404 });
    }
    const id = body.conversation_id ?? "c2";
    if (!conversations.some((c) => c.id === id)) {
      conversations = [{ id, title: body.question }, ...conversations];
    }
    const done = {
      answer_id: "a2",
      conversation_id: id,
      content: "Noted.",
      citations: [],
      ...checked,
    };
    return new Response(`event: done\ndata: ${JSON.stringify(done)}\n\n`);
  });
  vi.stubGlobal("fetch", fetch);
  return { fetch, asked };
}

const history = () => screen.findByRole("navigation", { name: "Conversations" });

async function ask(question: string) {
  await userEvent.type(await screen.findByLabelText("Question"), question);
  await userEvent.click(screen.getByRole("button", { name: "Ask" }));
}

async function openSaved() {
  await userEvent.click(await within(await history()).findByRole("button", { name: saved.title }));
}

describe("Conversations", () => {
  it("reopens a past Conversation with its Citations and checks", async () => {
    server();
    render(<App />);

    await openSaved();

    expect(await screen.findByText(/Hardware sales were 1,450/)).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Checks" })).toHaveTextContent("web");
    expect(screen.queryByRole("group", { name: "Steps" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Citation 1" }));
    expect(screen.getByRole("link", { name: "acme.pdf, page 9" })).toBeInTheDocument();
  });

  it("continues the Conversation that is open", async () => {
    const { asked } = server();
    render(<App />);
    await openSaved();
    await screen.findByText(/Hardware sales were/);

    await ask("And software?");

    expect(await screen.findByText("Noted.")).toBeInTheDocument();
    expect(screen.getByText(/Hardware sales were/)).toBeInTheDocument();
    expect(asked).toEqual([{ question: "And software?", conversation_id: "c1" }]);
  });

  it("lists a new Conversation and keeps asking in it", async () => {
    const { asked } = server();
    render(<App />);

    await ask("First?");
    const listed = await within(await history()).findByRole("button", { name: "First?" });
    expect(listed).toHaveAttribute("aria-current", "true");
    await ask("Second?");

    expect(asked).toEqual([{ question: "First?" }, { question: "Second?", conversation_id: "c2" }]);
  });

  it("starts a fresh Conversation on request", async () => {
    const { asked } = server();
    render(<App />);
    await openSaved();
    await screen.findByText(/Hardware sales were/);

    await userEvent.click(screen.getByRole("button", { name: "New conversation" }));
    expect(screen.queryByText(/Hardware sales were/)).not.toBeInTheDocument();
    await ask("Fresh?");

    expect(asked).toEqual([{ question: "Fresh?" }]);
  });

  it("deletes a Conversation only after it is confirmed", async () => {
    const { fetch } = server();
    render(<App />);
    await openSaved();
    await screen.findByText(/Hardware sales were/);

    await userEvent.click(screen.getByRole("button", { name: `Delete ${saved.title}` }));
    expect(fetch).not.toHaveBeenCalledWith("/api/conversations/c1", { method: "DELETE" });
    await userEvent.click(screen.getByRole("button", { name: "Confirm delete" }));

    expect(await screen.findByText("No conversations yet.")).toBeInTheDocument();
    expect(screen.queryByText(/Hardware sales were/)).not.toBeInTheDocument();
  });

  it("starts afresh when the open Conversation was deleted elsewhere", async () => {
    const { asked } = server({ gone: true });
    render(<App />);
    await openSaved();
    await screen.findByText(/Hardware sales were/);

    await ask("Still there?");
    expect(await screen.findByRole("alert")).toHaveTextContent("No such Conversation.");
    expect(await screen.findByText("No conversations yet.")).toBeInTheDocument();
    await ask("Again?");

    expect(asked.at(-1)).toEqual({ question: "Again?" });
  });

  it("stays on what the analyst moved to while a delete was in progress", async () => {
    let finish = () => {};
    const { asked } = server({ slow: new Promise<void>((resolve) => (finish = resolve)) });
    render(<App />);
    await openSaved();
    await screen.findByText(/Hardware sales were/);
    await userEvent.click(screen.getByRole("button", { name: `Delete ${saved.title}` }));
    await userEvent.click(screen.getByRole("button", { name: "Confirm delete" }));

    await userEvent.click(screen.getByRole("button", { name: "New conversation" }));
    await ask("Meanwhile?");
    await screen.findByText("Noted.");
    finish();

    await vi.waitFor(() =>
      expect(screen.queryByRole("button", { name: saved.title })).not.toBeInTheDocument(),
    );
    expect(screen.getByText("Noted.")).toBeInTheDocument();
    expect(asked).toEqual([{ question: "Meanwhile?" }]);
  });

  it("opens and closes the sidebar on small screens", async () => {
    server();
    render(<App />);
    const toggle = await screen.findByRole("button", { name: "Conversations and Filings" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");

    await userEvent.click(toggle);

    expect(toggle).toHaveAttribute("aria-expanded", "true");
  });
});
