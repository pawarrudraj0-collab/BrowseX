import { useState, useEffect, useCallback } from 'react';
import type { AppView } from './types/navigation';
import type { HealthResponse } from './types/health';
import type { PlannerStatusResponse } from './types/planner';
import type { TaskResponse } from './types/agent';
import { fetchHealthStatus } from './services/healthService';
import { subscribeBackendWakeState } from './services/api';
import { fetchPlannerStatus } from './services/plannerService';
import { listAllApprovals } from './services/approvalService';
import { Navbar } from './components/layout/Navbar';
import { Footer } from './components/layout/Footer';
import { CommandCentre } from './pages/CommandCentre';
import { LiveMission } from './pages/LiveMission';
import { ResearchReportView } from './pages/ResearchReport';
import { TaskHistory } from './pages/TaskHistory';
import { Approvals } from './pages/Approvals';
import { Settings } from './pages/Settings';

export function App() {
  const [currentView, setCurrentView] = useState<AppView>('command');
  const [activeTaskId, setActiveTaskId] = useState<string | null>(null);
  const [selectedReportTaskId, setSelectedReportTaskId] = useState<string | null>(null);

  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [planner, setPlanner] = useState<PlannerStatusResponse | null>(null);
  const [pendingApprovalsCount, setPendingApprovalsCount] = useState<number>(0);
  const [isTelemetryLoading, setIsTelemetryLoading] = useState<boolean>(false);
  const [isBackendWaking, setIsBackendWaking] = useState<boolean>(false);

  // Hash route parsing: #/command, #/mission/task_123, #/report/task_123, etc.
  const syncRouteFromHash = useCallback(() => {
    const hash = window.location.hash.replace(/^#\/?/, '').trim();
    if (!hash || hash === 'command') {
      setCurrentView('command');
      return;
    }

    const parts = hash.split('/');
    const viewName = parts[0] as AppView;

    if (['command', 'mission', 'report', 'history', 'approvals', 'settings'].includes(viewName)) {
      setCurrentView(viewName);
      if (parts[1]) {
        if (viewName === 'mission') setActiveTaskId(parts[1]);
        if (viewName === 'report') setSelectedReportTaskId(parts[1]);
      }
    }
  }, []);

  useEffect(() => {
    syncRouteFromHash();
    window.addEventListener('hashchange', syncRouteFromHash);
    return () => window.removeEventListener('hashchange', syncRouteFromHash);
  }, [syncRouteFromHash]);

  const navigateTo = (view: AppView, taskId?: string) => {
    setCurrentView(view);
    if (view === 'mission') {
      if (taskId) setActiveTaskId(taskId);
      window.location.hash = taskId ? `#/mission/${taskId}` : '#/mission';
    } else if (view === 'report') {
      if (taskId) setSelectedReportTaskId(taskId);
      window.location.hash = taskId ? `#/report/${taskId}` : '#/report';
    } else {
      window.location.hash = `#/${view}`;
    }
  };

  // Telemetry poll: health, planner, pending approvals
  const refreshTelemetry = useCallback(async () => {
    setIsTelemetryLoading(true);
    try {
      const [h, p, apprs] = await Promise.all([
        fetchHealthStatus().catch(() => null),
        fetchPlannerStatus().catch(() => null),
        listAllApprovals('pending', 20).catch(() => ({ task_id: '', total: 0, approvals: [] })),
      ]);
      setHealth(h);
      setPlanner(p);
      setPendingApprovalsCount(apprs.total);
    } catch {
      // In case of telemetry failure, immediately reset state so stale READY indicators cannot persist
      setHealth(null);
      setPlanner(null);
      setPendingApprovalsCount(0);
    } finally {
      setIsTelemetryLoading(false);
    }
  }, []);

  useEffect(() => subscribeBackendWakeState(setIsBackendWaking), []);

  useEffect(() => {
    void refreshTelemetry();
    const timer = setInterval(() => {
      if (document.hidden) return;
      void refreshTelemetry();
    }, 5000);
    return () => clearInterval(timer);
  }, [refreshTelemetry]);

  // Workflow callbacks
  const handleLaunchMission = (task: TaskResponse) => {
    setActiveTaskId(task.task_id);
    navigateTo('mission', task.task_id);
  };

  const handleSelectMission = (taskId: string) => {
    setActiveTaskId(taskId);
    navigateTo('mission', taskId);
  };

  const handleSelectReport = (taskId: string) => {
    setSelectedReportTaskId(taskId);
    navigateTo('report', taskId);
  };

  return (
    <div className="min-h-screen bg-[#090b0e] text-zinc-100 flex flex-col font-sans selection:bg-lime-500/30 selection:text-lime-200">
      <Navbar
        currentView={currentView}
        onNavigate={(v) => navigateTo(v)}
        health={health}
        planner={planner}
        pendingApprovalsCount={pendingApprovalsCount}
        activeTaskId={activeTaskId}
        onModelChanged={refreshTelemetry}
      />

      {isBackendWaking && (
        <div
          role="status"
          className="border-b border-amber-500/30 bg-amber-950/40 px-4 py-2 text-center font-mono text-xs text-amber-200"
        >
          Waking up backend service (free-tier cold start can take 30–60s). Retrying automatically...
        </div>
      )}

      <main className="flex-1 mx-auto w-full max-w-7xl px-4 sm:px-6 py-6 sm:py-8">
        {currentView === 'command' && (
          <CommandCentre
            health={health}
            planner={planner}
            onLaunchMission={handleLaunchMission}
            onSelectMission={handleSelectMission}
            onSelectReport={handleSelectReport}
            onRefreshTelemetry={() => void refreshTelemetry()}
            isRefreshing={isTelemetryLoading}
          />
        )}

        {currentView === 'mission' && (
          <LiveMission
            taskId={activeTaskId}
            onSelectReport={handleSelectReport}
            onSelectApprovals={() => navigateTo('approvals')}
            onSelectTask={(id) => handleSelectMission(id)}
          />
        )}

        {currentView === 'report' && (
          <ResearchReportView
            taskId={selectedReportTaskId || activeTaskId}
            onSelectTask={(id) => setSelectedReportTaskId(id)}
            onSelectMission={handleSelectMission}
          />
        )}

        {currentView === 'history' && (
          <TaskHistory
            onSelectMission={handleSelectMission}
            onSelectReport={handleSelectReport}
          />
        )}

        {currentView === 'approvals' && <Approvals />}

        {currentView === 'settings' && (
          <Settings
            health={health}
            planner={planner}
            onRecheckHealth={() => void refreshTelemetry()}
          />
        )}
      </main>

      <Footer />
    </div>
  );
}

export default App;
