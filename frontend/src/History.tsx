import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import type { ConversationSummary } from "./api";
import { Button } from "./components/ui/button";
import { cn } from "./lib/utils";

export function History({
  conversations,
  current,
  onNew,
  onOpen,
  onDelete,
}: {
  conversations?: ConversationSummary[]; // undefined while loading
  current?: string;
  onNew: () => void;
  onOpen: (id: string) => void;
  onDelete: (id: string) => void;
}) {
  const [doomed, setDoomed] = useState<string>();

  return (
    <nav aria-label="Conversations" className="flex flex-col gap-2">
      <Button className="h-10" onClick={onNew}>
        <Plus aria-hidden /> New conversation
      </Button>
      {conversations?.length === 0 && (
        <p className="px-2 text-sm text-muted-foreground">No conversations yet.</p>
      )}
      <ul className="flex flex-col gap-0.5">
        {conversations?.map(({ id, title }) => (
          <li
            key={id}
            className={cn(
              "group flex flex-wrap items-center rounded-lg hover:bg-muted",
              id === current && "bg-accent font-semibold text-primary hover:bg-accent",
            )}
          >
            <button
              aria-current={id === current}
              className="min-w-0 flex-1 cursor-pointer truncate rounded-lg px-2.5 py-2 text-left text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring"
              title={title}
              onClick={() => id !== current && onOpen(id)}
            >
              {title}
            </button>
            <Button
              variant="ghost"
              size="icon"
              className="text-muted-foreground md:opacity-0 md:group-hover:opacity-100 md:focus-visible:opacity-100"
              aria-label={`Delete ${title}`}
              onClick={() => setDoomed(id)}
            >
              <Trash2 aria-hidden />
            </Button>
            {doomed === id && (
              <div className="flex w-full justify-end gap-2 p-2">
                <Button variant="outline" size="sm" onClick={() => setDoomed(undefined)}>
                  Cancel
                </Button>
                <Button
                  variant="destructive"
                  size="sm"
                  onClick={() => {
                    setDoomed(undefined);
                    onDelete(id);
                  }}
                >
                  Confirm delete
                </Button>
              </div>
            )}
          </li>
        ))}
      </ul>
    </nav>
  );
}
