import { cva, type VariantProps } from "class-variance-authority";
import type { ComponentProps } from "react";

import { cn } from "../../lib/utils";

const badgeVariants = cva("inline-flex shrink-0 rounded-full px-2 py-0.5 text-xs font-medium", {
  variants: {
    variant: {
      muted: "bg-muted text-muted-foreground",
      success: "bg-success/15 text-success",
      destructive: "bg-destructive/15 text-destructive",
      warning: "bg-warning/15 text-warning",
      web: "bg-web/15 text-web",
    },
  },
  defaultVariants: { variant: "muted" },
});

export function Badge({
  className,
  variant,
  ...props
}: ComponentProps<"span"> & VariantProps<typeof badgeVariants>) {
  return <span className={cn(badgeVariants({ variant }), className)} {...props} />;
}
