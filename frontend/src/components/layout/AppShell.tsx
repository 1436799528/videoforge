import { ReactNode } from "react";
import { NavLink, Outlet } from "react-router-dom";
import {
  LayoutDashboard,
  PlusCircle,
  Search,
  PenTool,
  Layers,
  Library,
  Mic,
  Clapperboard,
  Bot,
  Store,
  Download,
  Settings,
  Flame,
  FolderKanban,
  Orbit,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";

const NAV: Array<{ to: string; label: string; icon: typeof LayoutDashboard; end?: boolean }> = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/projects/new", label: "Project Creation", icon: PlusCircle },
  { to: "/research", label: "Research Centre", icon: Search },
  { to: "/scripts", label: "Script Editor", icon: PenTool },
  { to: "/scenes", label: "Scene Planner", icon: Layers },
  { to: "/media", label: "Media Library", icon: Library },
  { to: "/voice", label: "Voice Studio", icon: Mic },
  { to: "/edit", label: "Editing Studio", icon: Clapperboard },
  { to: "/studio", label: "Autonomous Studio", icon: Orbit },
  { to: "/agents", label: "Agent Monitor", icon: Bot },
  { to: "/skills", label: "Skill Manager", icon: Store },
  { to: "/exports", label: "Export Centre", icon: Download },
  { to: "/settings", label: "Settings", icon: Settings },
];

function ResourcePill() {
  const { data } = useQuery({
    queryKey: ["dashboard"],
    queryFn: api.dashboard,
    refetchInterval: 15000,
    retry: 1,
  });
  const mb = data?.resources.available_memory_mb;
  const total = data?.resources.total_memory_mb;
  const pct = mb && total ? Math.round((mb / total) * 100) : null;
  return (
    <div className="hidden items-center gap-2 rounded-full border border-studio-700 bg-studio-850 px-3 py-1 text-[11px] text-studio-300 md:flex">
      <span className={cn("h-2 w-2 rounded-full", (pct ?? 100) < 20 ? "bg-amber-400" : "bg-emerald-400")} />
      {mb !== undefined ? `${mb.toFixed(0)} MB free` : "memory …"}
      <span className="text-studio-600">•</span>
      local-first
    </div>
  );
}

export function AppShell() {
  return (
    <div className="flex min-h-screen bg-studio-950">
      {/* Sidebar */}
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 flex-col border-r border-studio-800 bg-studio-900/60 md:flex">
        <div className="flex h-16 items-center gap-2 border-b border-studio-800 px-5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-ember-500 to-ember-600 shadow-glow">
            <Flame className="h-5 w-5 text-white" strokeWidth={2.2} />
          </div>
          <div className="leading-tight">
            <div className="text-sm font-extrabold tracking-widest text-studio-100">VIDEOFORGE</div>
            <div className="text-[10px] font-medium uppercase tracking-[0.3em] text-ember-400">AI Studio</div>
          </div>
        </div>
        <nav className="flex-1 space-y-0.5 overflow-y-auto px-3 py-4">
          {NAV.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                cn(
                  "flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition",
                  isActive
                    ? "bg-ember-500/10 font-medium text-ember-400"
                    : "text-studio-300 hover:bg-studio-800 hover:text-studio-100",
                )
              }
            >
              <Icon className="h-4 w-4 shrink-0" />
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="border-t border-studio-800 px-5 py-3 text-[10px] leading-relaxed text-studio-500">
          <div className="mb-1 flex items-center gap-1.5 font-semibold uppercase tracking-wider text-studio-400">
            <FolderKanban className="h-3 w-3" /> Local-first
          </div>
          Ollama + FFmpeg + Piper on this machine. No paid APIs required.
        </div>
      </aside>

      {/* Main column */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-16 items-center justify-between gap-4 border-b border-studio-800 bg-studio-950/80 px-4 backdrop-blur md:px-6">
          <MobileNav />
          <div className="hidden text-xs text-studio-500 md:block">
            Autonomous video production · <span className="text-studio-300">720p target</span>
          </div>
          <ResourcePill />
        </header>
        <main className="min-w-0 flex-1 px-4 py-5 md:px-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

function MobileNav() {
  return (
    <div className="flex items-center gap-2 md:hidden">
      <Flame className="h-5 w-5 text-ember-500" />
      <span className="text-sm font-bold tracking-widest">VIDEOFORGE</span>
      <div className="ml-2 flex gap-1 overflow-x-auto">
        {NAV.slice(0, 6).map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            className={({ isActive }) =>
              cn(
                "flex h-8 w-8 items-center justify-center rounded-lg border border-studio-800",
                isActive ? "border-ember-500/50 text-ember-400" : "text-studio-400",
              )
            }
            title={label}
          >
            <Icon className="h-4 w-4" />
          </NavLink>
        ))}
      </div>
    </div>
  );
}

export function PageHeader({ title, description, action }: { title: string; description?: string; action?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-bold tracking-tight text-studio-100">{title}</h1>
        {description && <p className="mt-1 max-w-2xl text-sm text-studio-400">{description}</p>}
      </div>
      {action && <div className="flex items-center gap-2">{action}</div>}
    </div>
  );
}
