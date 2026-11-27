import { type FormEvent, useState } from "react";

import { type Account, signIn } from "./api";
import { Brand } from "./Brand";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";

const PROMISES = [
  ["Page citations", "that open the filing"],
  ["SEC financial data", "with the query shown"],
  ["Unverified figures", "flagged, never hidden"],
];

export function SignIn({ onSignedIn }: { onSignedIn: (account: Account) => void }) {
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    setError("");
    setBusy(true);
    try {
      const action = creating ? "register" : "login";
      onSignedIn(await signIn(action, String(fields.get("email")), String(fields.get("password"))));
    } catch (reason) {
      setError((reason as Error).message);
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-y-auto md:grid md:grid-cols-[1.15fr_1fr]">
      <section className="flex flex-col justify-center gap-5 bg-[radial-gradient(circle_at_20%_15%,#1e4a8c,#0b1830_70%)] px-6 py-8 text-slate-300 md:px-[7%]">
        <Brand className="text-white" />
        <p className="font-serif text-3xl leading-tight font-semibold text-white md:text-5xl">
          Every number, traced to its source.
        </p>
        <p className="max-w-md">
          Ask about public company filings. Claims carry citations, and figures are checked against
          the evidence.
        </p>
        <ul className="hidden max-w-md md:block">
          {PROMISES.map(([what, how]) => (
            <li key={what} className="border-t border-white/15 py-2.5">
              <b className="text-white">{what}</b> {how}
            </li>
          ))}
        </ul>
      </section>
      <section className="grid flex-1 place-items-center bg-card px-6 py-8">
        <div className="flex w-full max-w-sm flex-col gap-4">
          <h2 className="text-2xl font-semibold tracking-tight">
            {creating ? "Create your account" : "Sign in to FilingLens"}
          </h2>
          <form onSubmit={submit} className="flex flex-col gap-3">
            <label className="flex flex-col gap-1 text-sm font-medium">
              Email
              <Input
                name="email"
                type="email"
                autoComplete="email"
                maxLength={254}
                required
                className="h-11"
              />
            </label>
            <label className="flex flex-col gap-1 text-sm font-medium">
              Password
              <Input
                name="password"
                type="password"
                autoComplete={creating ? "new-password" : "current-password"}
                minLength={creating ? 8 : undefined}
                maxLength={200}
                required
                className="h-11"
              />
            </label>
            {error && (
              <p role="alert" className="text-sm text-destructive">
                {error}
              </p>
            )}
            <Button className="h-11" disabled={busy}>
              {creating ? "Create account" : "Sign in"}
            </Button>
          </form>
          <Button
            type="button"
            variant="link"
            onClick={() => {
              setCreating(!creating);
              setError("");
            }}
          >
            {creating ? "I already have an account" : "Create an account"}
          </Button>
          <p className="text-center text-xs text-muted-foreground">
            Research facts with their sources. Not investment advice.
          </p>
        </div>
      </section>
    </div>
  );
}
