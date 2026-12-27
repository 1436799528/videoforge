import { HTMLAttributes } from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium uppercase tracking-wide",
  {
    variants: {
      tone: {
        neutral: "border-studio-700 bg-studio-800 text-studio-300",
        success: "border-emerald-800 bg-emerald-950/60 text-emerald-300",
        warning: "border-amber-800 bg-amber-950/60 text-amber-300",
        danger: "border-red-900 bg-red-950/60 text-red-300",
        ember: "border-ember-600/60 bg-ember-500/10 text-ember-400",
        info: "border-sky-800 bg-sky-950/60 text-sky-300",
      },
    },
    defaultVariants: { tone: "neutral" },
  },
);

export interface BadgeProps
  extends HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {}

export function Badge({ className, tone, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ tone }), className)} {...props} />;
}
