import { FileSearch, LogOut } from "lucide-react";
import { useEffect, useState } from "react";

import { type Account, currentAccount, onSessionEnd, signOut } from "./api";
import { Button } from "./components/ui/button";
import { SignIn } from "./SignIn";
import { Workspace } from "./Workspace";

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
    <div className="flex min-h-dvh flex-col">
      <header className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-border bg-card px-4 py-3">
        <FileSearch aria-hidden className="size-6 text-primary" />
        <div className="mr-auto">
          <h1 className="text-lg leading-tight font-semibold">FilingLens</h1>
          <p className="text-xs text-muted-foreground">
            Research facts with their sources. Not investment advice.
          </p>
        </div>
        {account && (
          <div className="flex items-center gap-2 text-sm">
            <span className="break-all text-muted-foreground">{account.email}</span>
            <Button variant="outline" size="sm" onClick={leave}>
              <LogOut aria-hidden /> Sign out
            </Button>
          </div>
        )}
      </header>
      {error && (
        <p role="alert" className="px-4 py-2 text-sm text-destructive">
          {error}
        </p>
      )}
      <main className="flex flex-1 flex-col">
        {account === null && <SignIn onSignedIn={setAccount} />}
        {account && <Workspace key={account.id} pollMs={pollMs} />}
      </main>
    </div>
  );
}
