import { PanelLeft } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import { type ConversationSummary, deleteConversation, listConversations } from "./api";
import { Chat } from "./Chat";
import { Button } from "./components/ui/button";
import { Filings } from "./Filings";
import { History } from "./History";
import { cn } from "./lib/utils";

/** The Conversation on screen, if saved yet. A new `view` starts the screen afresh. */
type Open = { view: number; id?: string };

export function Workspace({ pollMs }: { pollMs: number }) {
  const [conversations, setConversations] = useState<ConversationSummary[]>();
  const [open, setOpen] = useState<Open>({ view: 0 });
  const [error, setError] = useState("");
  const [sidebar, setSidebar] = useState(false); // only small screens can close it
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
    <div className="mx-auto flex w-full max-w-6xl flex-1 flex-col gap-4 p-4 md:grid md:grid-cols-[18rem_minmax(0,1fr)] md:items-start">
      <Button
        variant="outline"
        className="md:hidden"
        aria-expanded={sidebar}
        aria-controls="sidebar"
        onClick={() => setSidebar(!sidebar)}
      >
        <PanelLeft aria-hidden /> Conversations and Filings
      </Button>
      <div id="sidebar" className={cn("flex-col gap-4 md:flex", sidebar ? "flex" : "hidden")}>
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
        <Filings pollMs={pollMs} />
      </div>
      <Chat
        key={open.view}
        conversationId={open.id}
        onAnswered={(id) => answered(open.view, id)}
        onGone={() => gone(open.view)}
      />
    </div>
  );
}
