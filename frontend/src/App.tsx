import { useEffect, useState } from "react";

import { type Account, currentAccount, onSessionEnd, signOut } from "./api";
import { Chat } from "./Chat";
import { Filings } from "./Filings";
import { SignIn } from "./SignIn";

export function App({ pollMs = 1500 }: { pollMs?: number }) {
  // undefined until the server has said whether anyone is signed in
  const [account, setAccount] = useState<Account | null>();
  const [error, setError] = useState("");

  useEffect(() => {
    onSessionEnd(() => setAccount(null));
    currentAccount().then(setAccount, (reason: Error) => setError(reason.message));
  }, []);

  async function leave() {
    setError("");
    try {
      await signOut();
      setAccount(null);
    } catch (reason) {
      setError((reason as Error).message);
    }
  }

  return (
    <main>
      <header>
        <h1>FilingLens</h1>
        <p>Research facts with their sources. Not investment advice.</p>
        {account && (
          <p>
            <span>{account.email}</span> <button onClick={leave}>Sign out</button>
          </p>
        )}
        {error && <p role="alert">{error}</p>}
      </header>
      {account === null && <SignIn onSignedIn={setAccount} />}
      {account && (
        <>
          <Filings pollMs={pollMs} />
          <Chat />
        </>
      )}
    </main>
  );
}
