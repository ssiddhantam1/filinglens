import { Chat } from "./Chat";
import { Filings } from "./Filings";

export function App({ pollMs = 1500 }: { pollMs?: number }) {
  return (
    <main>
      <header>
        <h1>FilingLens</h1>
        <p>Research facts with their sources. Not investment advice.</p>
      </header>
      <Filings pollMs={pollMs} />
      <Chat />
    </main>
  );
}
