import { useCallback, useEffect, useRef, useState } from "react";

import { type ConversationSummary, deleteConversation, listConversations } from "./api";
import { Chat } from "./Chat";
import { Filings } from "./Filings";
import { History } from "./History";

/** What the chat is showing. A new `view` starts it afresh. */
type Open = { view: number; id?: string };

export function Workspace({ pollMs }: { pollMs: number }) {
  const [conversations, setConversations] = useState<ConversationSummary[]>();
  const [open, setOpen] = useState<Open>({ view: 0 });
  const [error, setError] = useState("");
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

  const show = (id?: string) => setOpen({ view: ++views.current, id });

  function answered(view: number, id: string) {
    // An Answer that finishes after the analyst moved on must not pull them back.
    setOpen((current) => (current.view === view ? { view, id } : current));
    void refresh();
  }

  async function remove(id: string) {
    setError("");
    try {
      await deleteConversation(id);
      if (open.id === id) show();
    } catch (reason) {
      setError((reason as Error).message);
    }
    await refresh();
  }

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-1 flex-col-reverse gap-4 p-4 md:grid md:grid-cols-[18rem_minmax(0,1fr)] md:items-start">
      <div className="flex flex-col gap-4">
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
      <Chat key={open.view} conversationId={open.id} onAnswered={(id) => answered(open.view, id)} />
    </div>
  );
}
