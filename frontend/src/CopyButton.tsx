import { Check, Copy } from "lucide-react";
import { useEffect, useState } from "react";

import { Button } from "./components/ui/button";
import { asText } from "./readable";

export function CopyButton({ answer }: { answer: string }) {
  const [outcome, setOutcome] = useState<"Copied" | "Could not copy">();

  useEffect(() => {
    if (!outcome) return;
    const timer = setTimeout(() => setOutcome(undefined), 1500);
    return () => clearTimeout(timer);
  }, [outcome]);

  async function copy() {
    try {
      await navigator.clipboard.writeText(asText(answer));
      setOutcome("Copied");
    } catch {
      setOutcome("Could not copy"); // for example, on a page that is not served securely
    }
  }

  return (
    <div className="-mt-2 flex items-center gap-1 self-start text-muted-foreground">
      <Button variant="ghost" size="icon" aria-label="Copy answer" title="Copy" onClick={copy}>
        {outcome === "Copied" ? <Check aria-hidden /> : <Copy aria-hidden />}
      </Button>
      <span role="status" className="text-xs">
        {outcome}
      </span>
    </div>
  );
}
