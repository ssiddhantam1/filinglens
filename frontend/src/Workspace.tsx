import { PanelLeft, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import { type ConversationSummary, deleteConversation, listConversations } from "./api";
import { Chat } from "./Chat";
import { Button } from "./components/ui/button";
import { Filings } from "./Filings";
import { History } from "./History";
import { cn } from "./lib/utils";
import { suggestionsFor } from "./suggestions";

/** The Conversation on screen, if saved yet. A new `view` starts the screen afresh. */
type Open = { view: number; id?: string };

export function Workspace({
  pollMs,
  onTrace,
  onChunks,
}: {
  pollMs: number;
  onTrace: (answerId: string) => void;
  onChunks: (filingId: string) => void;
}) {
  const [conversations, setConversations] = useState<ConversationSummary[]>();
  const [open, setOpen] = useState<Open>({ view: 0 });
  const [error, setError] = useState("");
  const [sidebar, setSidebar] = useState(false); // only small screens can close it
  const [ready, setReady] = useState<string[]>([]); // names of the Filings that can be asked about
  const views = useRef(0);

  const refresh = useCallback(async () => {
    try {
      setConversations(await listConversations());
    } catch (reason) {
      setError((reason as Error).message);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  function show(id?: string) {
    setSidebar(false);
    setOpen({ view: ++views.current, id });
  }

  function answered(view: number, id: string) {
    const reread = ++views.current;
    setOpen((current) => {
      if (current.view === view) return { view, id };
      // Reopened while this Answer was being written: read it again to include it.
      // Otherwise the analyst has moved on and must not be pulled back.
      return current.id === id ? { view: reread, id } : current;
    });
    void refresh();
  }

  function gone(view: number) {
    // Keeps what is on screen; the next Question starts a new Conversation.
    setOpen((current) => (current.view === view ? { view } : current));
    void refresh();
  }

  async function remove(id: string) {
    setError("");
    try {
      await deleteConversation(id);
      // Judged now, not when the delete began: the analyst may have moved on.
      const fresh = ++views.current;
      setOpen((current) => (current.id === id ? { view: fresh } : current));
    } catch (reason) {
      setError((reason as Error).message);
    }
    await refresh();
  }

  return (
    <div className="relative grid min-h-0 flex-1 grid-cols-1 grid-rows-[auto_minmax(0,1fr)] md:grid-cols-[17rem_minmax(0,1fr)] md:grid-rows-1 lg:grid-cols-[17rem_minmax(0,1fr)_minmax(20rem,26rem)]">
      <Button
        variant="outline"
        size="sm"
        className="m-2 justify-self-start md:hidden"
        aria-expanded={sidebar}
        aria-controls="sidebar"
        onClick={() => setSidebar(!sidebar)}
      >
        <PanelLeft aria-hidden /> Conversations and Filings
      </Button>
      {sidebar && (
        <div
          aria-hidden
          className="fixed inset-0 z-20 bg-slate-900/40 md:hidden"
          onClick={() => setSidebar(false)}
        />
      )}
      <div
        id="sidebar"
        className={cn(
          "min-h-0 flex-col gap-4 overflow-y-auto border-r border-border bg-sidebar p-3 md:static md:flex md:w-auto md:shadow-none",
          sidebar ? "fixed inset-y-0 left-0 z-30 flex w-[86%] max-w-80 shadow-2xl" : "hidden",
        )}
      >
        <Button
          variant="ghost"
          size="sm"
          className="self-end md:hidden"
          onClick={() => setSidebar(false)}
        >
          <X aria-hidden /> Close
        </Button>
        {error && (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        )}
        <History
          conversations={conversations}
          current={open.id}
          onNew={() => show()}
          onOpen={show}
          onDelete={remove}
        />
        <Filings pollMs={pollMs} onReady={setReady} onChunks={onChunks} />
      </div>
      <Chat
        key={open.view}
        conversationId={open.id}
        suggestions={suggestionsFor(ready)}
        onAnswered={(id) => answered(open.view, id)}
        onGone={() => gone(open.view)}
        onTrace={onTrace}
      />
    </div>
  );
}
