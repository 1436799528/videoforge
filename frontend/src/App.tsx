import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { HashRouter, Route, Routes } from "react-router-dom";
import { AppShell } from "@/components/layout/AppShell";
import { ToastProvider } from "@/components/ui/toast";
import { ActiveProjectProvider } from "@/components/layout/ProjectPicker";
import { DashboardPage } from "@/pages/Dashboard";
import { ProjectCreationPage } from "@/pages/ProjectCreation";
import { ResearchCentrePage } from "@/pages/ResearchCentre";
import { ScriptEditorPage } from "@/pages/ScriptEditor";
import { ScenePlannerPage } from "@/pages/ScenePlanner";
import { MediaLibraryPage } from "@/pages/MediaLibrary";
import { VoiceStudioPage } from "@/pages/VoiceStudio";
import { EditingStudioPage } from "@/pages/EditingStudio";
import { AgentMonitorPage } from "@/pages/AgentMonitor";
import { SkillManagerPage } from "@/pages/SkillManager";
import { ExportCentrePage } from "@/pages/ExportCentre";
import { SettingsPage } from "@/pages/Settings";
import { AutonomousStudioPage } from "@/pages/AutonomousStudio";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 5_000,
      refetchOnWindowFocus: false,
    },
  },
});

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <HashRouter>
          <ActiveProjectProvider>
          <Routes>
            <Route element={<AppShell />}>
              <Route path="/" element={<DashboardPage />} />
              <Route path="/projects/new" element={<ProjectCreationPage />} />
              <Route path="/research" element={<ResearchCentrePage />} />
              <Route path="/scripts" element={<ScriptEditorPage />} />
              <Route path="/scenes" element={<ScenePlannerPage />} />
              <Route path="/media" element={<MediaLibraryPage />} />
              <Route path="/voice" element={<VoiceStudioPage />} />
              <Route path="/edit" element={<EditingStudioPage />} />
              <Route path="/agents" element={<AgentMonitorPage />} />
              <Route path="/skills" element={<SkillManagerPage />} />
              <Route path="/exports" element={<ExportCentrePage />} />
              <Route path="/studio" element={<AutonomousStudioPage />} />
              <Route path="/settings" element={<SettingsPage />} />
              <Route path="*" element={<DashboardPage />} />
            </Route>
          </Routes>
          </ActiveProjectProvider>
        </HashRouter>
      </ToastProvider>
    </QueryClientProvider>
  );
}
