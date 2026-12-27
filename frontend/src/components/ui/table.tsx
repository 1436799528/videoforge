import { ReactNode } from "react";
import { cn } from "@/lib/utils";

export function Table({ className, children }: { className?: string; children: ReactNode }) {
  return (
    <div className={cn("overflow-x-auto rounded-lg border border-studio-800", className)}>
      <table className="w-full text-left text-sm">{children}</table>
    </div>
  );
}

export function Th({ children, className }: { children?: ReactNode; className?: string }) {
  return (
    <th
      className={cn(
        "border-b border-studio-800 bg-studio-850/60 px-4 py-2.5 text-[11px] font-semibold uppercase tracking-wider text-studio-400",
        className,
      )}
    >
      {children}
    </th>
  );
}

export function Td({ children, className }: { children?: ReactNode; className?: string }) {
  return <td className={cn("border-b border-studio-800/60 px-4 py-2.5 align-middle text-studio-200", className)}>{children}</td>;
}
