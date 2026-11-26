import { type FormEvent, useState } from "react";

import { type Account, signIn } from "./api";
import { Button } from "./components/ui/button";
import { Card } from "./components/ui/card";
import { Input } from "./components/ui/input";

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
    <Card className="m-auto flex w-full max-w-sm flex-col gap-4 p-6">
      <h2 className="text-lg font-semibold">
        {creating ? "Create your account" : "Sign in to FilingLens"}
      </h2>
      <form onSubmit={submit} className="flex flex-col gap-3">
        <label className="flex flex-col gap-1 text-sm font-medium">
          Email
          <Input name="email" type="email" autoComplete="email" maxLength={254} required />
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
          />
        </label>
        {error && (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        )}
        <Button disabled={busy}>{creating ? "Create account" : "Sign in"}</Button>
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
    </Card>
  );
}
