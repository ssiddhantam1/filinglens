import { LogOut } from "lucide-react";
import { useEffect, useState } from "react";

import { type Account, currentAccount, onSessionEnd, signOut } from "./api";
import { Brand } from "./Brand";
import { Button } from "./components/ui/button";
import { cn } from "./lib/utils";
import { SignIn } from "./SignIn";
import { Traces } from "./Traces";
import { Workspace } from "./Workspace";

export function App({ pollMs = 1500 }: { pollMs?: number }) {
  // undefined until the server has said whether anyone is signed in
  const [account, setAccount] = useState<Account | null>();
  const [error, setError] = useState("");
  // null: the research screen. Otherwise the traces, opened at one Answer's if named.
  const [traces, setTraces] = useState<{ answerId?: string } | null>(null);

  useEffect(() => {
    onSessionEnd(() => setAccount(null));
    currentAccount().then(setAccount, (reason: Error) => setError(reason.message));
  }, []);

  async function leave() {
    setError("");
    try {
      await signOut();
      setAccount(null);
      setTraces(null);
    } catch (reason) {
      setError((reason as Error).message);
    }
  }

  return (
    <div className="flex h-dvh flex-col">
      {account !== null && (
        <header className="flex h-14 shrink-0 items-center gap-4 border-b border-border bg-card px-4">
          <Brand />
          {account && (
            <nav aria-label="Screens" className="flex gap-1">
              <Button
                variant="ghost"
                size="sm"
                aria-current={!traces}
                className={cn(!traces && "bg-accent text-primary")}
                onClick={() => setTraces(null)}
              >
                Research
              </Button>
              <Button
                variant="ghost"
                size="sm"
                aria-current={!!traces}
                className={cn(traces && "bg-accent text-primary")}
                onClick={() => !traces && setTraces({})}
              >
                Traces
              </Button>
            </nav>
          )}
          <p className="mr-auto hidden text-xs text-muted-foreground lg:block">
            Research facts with their sources. Not investment advice.
          </p>
          {account && (
            <div className="ml-auto flex min-w-0 items-center gap-2 text-sm">
              <span
                aria-hidden
                className="grid size-7 shrink-0 place-items-center rounded-full bg-accent text-xs font-bold text-primary uppercase"
              >
                {account.email.slice(0, 2)}
              </span>
              <span className="hidden truncate text-muted-foreground sm:block">
                {account.email}
              </span>
              <Button variant="ghost" size="sm" onClick={leave}>
                <LogOut aria-hidden /> Sign out
              </Button>
            </div>
          )}
        </header>
      )}
      {error && (
        <p role="alert" className="px-4 py-2 text-sm text-destructive">
          {error}
        </p>
      )}
      <main className="flex min-h-0 flex-1 flex-col">
        {account === null && <SignIn onSignedIn={setAccount} />}
        {account && (
          // Kept while the traces show, so the Conversation on screen is not lost.
          <div
            hidden={!!traces}
            className={cn("min-h-0 flex-1 flex-col", traces ? "hidden" : "flex")}
          >
            <Workspace
              key={account.id}
              pollMs={pollMs}
              onTrace={(answerId) => setTraces({ answerId })}
            />
          </div>
        )}
        {account && traces && <Traces answerId={traces.answerId} />}
      </main>
    </div>
  );
}
