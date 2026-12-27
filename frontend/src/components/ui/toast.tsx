import { HTMLAttributes, createContext, useContext, useState, useCallback, ReactNode } from "react";
import { X, CheckCircle2, AlertTriangle, Info } from "lucide-react";
import { cn } from "@/lib/utils";

type ToastTone = "success" | "error" | "info";
interface ToastItem {
  id: number;
  tone: ToastTone;
  message: string;
}

const ToastContext = createContext<{ toast: (message: string, tone?: ToastTone) => void }>({
  toast: () => undefined,
});

export function useToast() {
  return useContext(ToastContext);
}

let counter = 0;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);

  const toast = useCallback((message: string, tone: ToastTone = "info") => {
    const id = ++counter;
    setItems((prev) => [...prev.slice(-2), { id, tone, message }]);
    window.setTimeout(() => {
      setItems((prev) => prev.filter((item) => item.id !== id));
    }, 5000);
  }, []);

  return (
    <ToastContext.Provider value={{ toast }}>
      {children}
      <div className="pointer-events-none fixed bottom-4 right-4 z-50 flex w-96 max-w-[calc(100vw-2rem)] flex-col gap-2">
        {items.map((item) => (
          <div
            key={item.id}
            className={cn(
              "pointer-events-auto flex items-start gap-2 rounded-lg border px-3 py-2 text-sm shadow-lg backdrop-blur",
              item.tone === "success" && "border-emerald-800 bg-emerald-950/90 text-emerald-200",
              item.tone === "error" && "border-red-900 bg-red-950/90 text-red-200",
              item.tone === "info" && "border-studio-700 bg-studio-850/95 text-studio-100",
            )}
          >
            {item.tone === "success" && <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />}
            {item.tone === "error" && <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />}
            {item.tone === "info" && <Info className="mt-0.5 h-4 w-4 shrink-0" />}
            <span className="flex-1 leading-snug">{item.message}</span>
            <button
              aria-label="dismiss"
              className="text-current opacity-60 transition hover:opacity-100"
              onClick={() => setItems((prev) => prev.filter((t) => t.id !== item.id))}
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function Spinner({ className }: HTMLAttributes<HTMLSpanElement>) {
  return (
    <span
      className={cn(
        "inline-block h-4 w-4 animate-spin rounded-full border-2 border-studio-600 border-t-ember-500",
        className,
      )}
    />
  );
}

export function EmptyState({ title, hint, action }: { title: string; hint?: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-studio-700 px-6 py-12 text-center">
      <p className="text-sm font-medium text-studio-300">{title}</p>
      {hint && <p className="max-w-md text-xs leading-relaxed text-studio-500">{hint}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}
