import { type FormEvent, useState } from "react";

import { type Account, signIn } from "./api";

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
    <section className="sign-in">
      <h2>{creating ? "Create your account" : "Sign in to FilingLens"}</h2>
      <form onSubmit={submit}>
        <label>
          Email
          <input name="email" type="email" autoComplete="email" maxLength={254} required />
        </label>
        <label>
          Password
          <input
            name="password"
            type="password"
            autoComplete={creating ? "new-password" : "current-password"}
            minLength={creating ? 8 : undefined}
            maxLength={200}
            required
          />
        </label>
        {error && <p role="alert">{error}</p>}
        <button disabled={busy}>{creating ? "Create account" : "Sign in"}</button>
      </form>
      <button
        type="button"
        onClick={() => {
          setCreating(!creating);
          setError("");
        }}
      >
        {creating ? "I already have an account" : "Create an account"}
      </button>
    </section>
  );
}
