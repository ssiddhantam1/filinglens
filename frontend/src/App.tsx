import { LogOut } from "lucide-react";
import { useEffect, useState } from "react";

import { type Account, currentAccount, onSessionEnd, signOut } from "./api";
import { Brand } from "./Brand";
import { Chunks } from "./Chunks";
import { Button } from "./components/ui/button";
import { cn } from "./lib/utils";
import { SignIn } from "./SignIn";
import { Traces } from "./Traces";
import { Workspace } from "./Workspace";

type Screen =
  | { name: "research" }
  | { name: "traces"; answerId?: string } // opened at one Answer's, if named
  | { name: "chunks"; filingId?: string };

const SCREENS = [
  ["research", "Research"],
  ["chunks", "Chunks"],
  ["traces", "Traces"],
] as const;

export function App({ pollMs = 1500 }: { pollMs?: number }) {
  // undefined until the server has said whether anyone is signed in
  const [account, setAccount] = useState<Account | null>();
  const [error, setError] = useState("");
  const [screen, setScreen] = useState<Screen>({ name: "research" });
  const research = screen.name === "research";

  useEffect(() => {
    onSessionEnd(() => setAccount(null));
    currentAccount().then(setAccount, (reason: Error) => setError(reason.message));
  }, []);

  async function leave() {
    setError("");
    try {
      await signOut();
      setAccount(null);
      setScreen({ name: "research" });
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
              {SCREENS.map(([name, label]) => (
                <Button
                  key={name}
                  variant="ghost"
                  size="sm"
                  aria-current={screen.name === name}
                  className={cn(screen.name === name && "bg-accent text-primary")}
                  onClick={() => screen.name !== name && setScreen({ name } as Screen)}
                >
                  {label}
                </Button>
              ))}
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
          // Kept while another screen shows, so the Conversation on screen is not lost.
          <div
            hidden={!research}
            className={cn("min-h-0 flex-1 flex-col", research ? "flex" : "hidden")}
          >
            <Workspace
              key={account.id}
              pollMs={pollMs}
              onTrace={(answerId) => setScreen({ name: "traces", answerId })}
              onChunks={(filingId) => setScreen({ name: "chunks", filingId })}
            />
          </div>
        )}
        {account && screen.name === "traces" && <Traces answerId={screen.answerId} />}
        {account && screen.name === "chunks" && <Chunks filingId={screen.filingId} />}
      </main>
    </div>
  );
}
