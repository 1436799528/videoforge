import { createContext, useContext, useEffect, useMemo, useState, ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import { Select } from "@/components/ui/forms";

interface ActiveProjectContextValue {
  projectId: number | null;
  setProjectId: (id: number | null) => void;
}

const ActiveProjectContext = createContext<ActiveProjectContextValue>({
  projectId: null,
  setProjectId: () => undefined,
});

const STORAGE_KEY = "videoforge.activeProjectId";

export function ActiveProjectProvider({ children }: { children: ReactNode }) {
  const [projectId, setProjectIdState] = useState<number | null>(() => {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    const parsed = raw ? Number(raw) : NaN;
    return Number.isFinite(parsed) ? parsed : null;
  });

  const setProjectId = (id: number | null) => {
    setProjectIdState(id);
    if (id === null) {
      window.localStorage.removeItem(STORAGE_KEY);
    } else {
      window.localStorage.setItem(STORAGE_KEY, String(id));
    }
  };

  const value = useMemo(() => ({ projectId, setProjectId }), [projectId]);
  return <ActiveProjectContext.Provider value={value}>{children}</ActiveProjectContext.Provider>;
}

export function useActiveProject() {
  return useContext(ActiveProjectContext);
}

/** Dropdown listing all projects; also used to auto-select the newest. */
export function ProjectPicker() {
  const { projectId, setProjectId } = useActiveProject();
  const { data: projects } = useQuery({ queryKey: ["projects"], queryFn: api.listProjects });

  useEffect(() => {
    if (projectId === null && projects && projects.length > 0) {
      setProjectId(projects[0].id);
    }
  }, [projects, projectId, setProjectId]);

  return (
    <Select
      aria-label="Active project"
      value={projectId === null ? "" : String(projectId)}
      onChange={(event) => setProjectId(event.target.value ? Number(event.target.value) : null)}
      className="w-64"
    >
      <option value="">Select a project…</option>
      {(projects ?? []).map((project) => (
        <option key={project.id} value={project.id}>
          #{project.id} · {project.name}
        </option>
      ))}
    </Select>
  );
}
