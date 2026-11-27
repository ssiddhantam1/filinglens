import { cn } from "./lib/utils";

export function Brand({ className }: { className?: string }) {
  return (
    <div className={cn("flex items-center gap-2.5", className)}>
      <span
        aria-hidden
        className="grid size-7 place-items-center rounded-lg bg-linear-to-br from-primary to-teal-700 font-serif text-base font-bold text-white"
      >
        F
      </span>
      <h1 className="text-[17px] font-bold tracking-tight">FilingLens</h1>
    </div>
  );
}
