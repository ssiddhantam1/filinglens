import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import type { ConversationSummary } from "./api";
import { Button } from "./components/ui/button";
import { Card } from "./components/ui/card";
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
    <Card>
      <nav aria-label="Conversations" className="flex flex-col gap-2">
        <Button variant="outline" size="sm" onClick={onNew}>
          <Plus aria-hidden /> New conversation
        </Button>
        {conversations?.length === 0 && (
          <p className="text-sm text-muted-foreground">No conversations yet.</p>
        )}
        <ul className="flex max-h-72 flex-col gap-1 overflow-y-auto">
          {conversations?.map(({ id, title }) => (
            <li key={id} className="flex flex-wrap items-center gap-1">
              <button
                aria-current={id === current}
                className={cn(
                  "min-w-0 flex-1 cursor-pointer truncate rounded-md px-2 py-1.5 text-left text-sm outline-none hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring",
                  id === current && "bg-muted font-medium",
                )}
                title={title}
                onClick={() => id !== current && onOpen(id)}
              >
                {title}
              </button>
              <Button
                variant="ghost"
                size="icon"
                aria-label={`Delete ${title}`}
                onClick={() => setDoomed(id)}
              >
                <Trash2 aria-hidden />
              </Button>
              {doomed === id && (
                <div className="flex w-full justify-end gap-2">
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
    </Card>
  );
}
