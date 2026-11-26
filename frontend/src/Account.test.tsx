import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { App } from "./App";

const ana = { id: "u1", email: "ana@example.com" };
const refused = (status: number, detail: string) => Response.json({ detail }, { status });

function server(routes: Record<string, () => Response>) {
  const fetch = vi.fn(async (url: string, _init?: RequestInit) => {
    if (routes[url]) return routes[url]();
    if (url === "/api/auth/me") return refused(401, "Sign in to continue.");
    return Response.json([]);
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

async function fill(email: string, password: string) {
  await userEvent.type(await screen.findByLabelText("Email"), email);
  await userEvent.type(screen.getByLabelText("Password"), password);
}

describe("Accounts", () => {
  it("asks a visitor to sign in before showing anything", async () => {
    const fetch = server({});
    render(<App />);

    expect(await screen.findByRole("button", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.queryByLabelText("Question")).not.toBeInTheDocument();
    expect(fetch).not.toHaveBeenCalledWith("/api/filings", expect.anything());
  });

  it("opens the app after signing in", async () => {
    const fetch = server({ "/api/auth/login": () => Response.json(ana) });
    render(<App />);

    await fill("ana@example.com", "correct horse battery");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByLabelText("Question")).toBeInTheDocument();
    expect(screen.getByText("ana@example.com")).toBeInTheDocument();
    const [, init] = fetch.mock.calls.find(([url]) => url === "/api/auth/login")!;
    expect(JSON.parse(init!.body as string)).toEqual({
      email: "ana@example.com",
      password: "correct horse battery",
    });
  });

  it("says why signing in was refused", async () => {
    server({ "/api/auth/login": () => refused(401, "Wrong email or password.") });
    render(<App />);

    await fill("ana@example.com", "nope");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Wrong email or password.");
  });

  it("creates an account", async () => {
    const fetch = server({
      "/api/auth/register": () => Response.json(ana, { status: 201 }),
    });
    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Create an account" }));
    await fill("ana@example.com", "correct horse battery");
    await userEvent.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByLabelText("Question")).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledWith("/api/auth/register", expect.anything());
  });

  it("signs out", async () => {
    server({
      "/api/auth/me": () => Response.json(ana),
      "/api/auth/logout": () => new Response(null, { status: 204 }),
    });
    render(<App />);

    await userEvent.click(await screen.findByRole("button", { name: "Sign out" }));

    expect(await screen.findByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });

  it("returns to the sign-in form when the session has ended", async () => {
    server({
      "/api/auth/me": () => Response.json(ana),
      "/api/filings": () => refused(401, "Sign in to continue."),
    });
    render(<App />);

    expect(await screen.findByRole("button", { name: "Sign in" })).toBeInTheDocument();
  });

  it("says when the server cannot be reached", async () => {
    server({ "/api/auth/me": () => refused(500, "Something broke.") });
    render(<App />);

    expect(await screen.findByRole("alert")).toHaveTextContent("Something broke.");
  });
});
