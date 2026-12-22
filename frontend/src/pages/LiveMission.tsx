import { useState, useEffect, useCallback, useRef } from 'react';
import type { TaskResponse, TaskEvent } from '../types/agent';
import type { ResearchFinding } from '../types/research';
import { getTask, getTaskEvents, getTaskTrace, killTask, listTasks } from '../services/agentService';
import { getTaskFindings } from '../services/researchService';
import { StatusBadge } from '../components/common/StatusBadge';
import { TelemetryCards } from '../components/mission/TelemetryCards';
import { ExecutionTimeline } from '../components/mission/ExecutionTimeline';
import { ObservationViewer } from '../components/mission/ObservationViewer';
import { StopIcon, CopyIcon, ShieldAlertIcon, FileTextIcon, DownloadIcon } from '../components/common/Icons';
import { Modal } from '../components/common/Modal';

interface LiveMissionProps {
  taskId: string | null;
  onSelectReport: (taskId: string) => void;
  onSelectApprovals: () => void;
  onSelectTask: (taskId: string) => void;
}

const TERMINAL_STATES = new Set(['COMPLETED', 'PARTIAL', 'FAILED', 'BLOCKED', 'CANCELLED']);

export function LiveMission({
  taskId,
  onSelectReport,
  onSelectApprovals,
  onSelectTask,
}: LiveMissionProps) {
  const [task, setTask] = useState<TaskResponse | null>(null);
  const [events, setEvents] = useState<TaskEvent[]>([]);
  const [findings, setFindings] = useState<ResearchFinding[]>([]);
  const [availableTasks, setAvailableTasks] = useState<TaskResponse[]>([]);

  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [killModalOpen, setKillModalOpen] = useState(false);
  const [isKilling, setIsKilling] = useState(false);
  const [killError, setKillError] = useState<string | null>(null);

  const [copiedId, setCopiedId] = useState(false);
  const [isExportingTrace, setIsExportingTrace] = useState(false);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const pollingTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const handleExportTrace = async () => {
    if (!taskId) return;
    setIsExportingTrace(true);
    try {
      const trace = await getTaskTrace(taskId);
      const blob = new Blob([JSON.stringify(trace, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `browsex_trace_${taskId}.json`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      console.error('Failed to export trace:', err);
    } finally {
      setIsExportingTrace(false);
    }
  };

  // Fetch list of tasks for the quick task switcher
  useEffect(() => {
    const controller = new AbortController();
    listTasks(10, 0, controller.signal)
      .then((res) => {
        setAvailableTasks(res.tasks);
        // If no taskId passed, default to most recent active or first task
        if (!taskId && res.tasks.length > 0) {
          const active = res.tasks.find((t) => t.status === 'active') || res.tasks[0];
          onSelectTask(active.task_id);
        }
      })
      .catch(() => {});
    return () => controller.abort();
  }, [taskId, onSelectTask]);

  const loadTaskData = useCallback(async (id: string, signal?: AbortSignal) => {
    try {
      const [taskRes, eventsRes, findingsRes] = await Promise.all([
        getTask(id, signal),
        getTaskEvents(id, 100, 0, signal),
        getTaskFindings(id, signal).catch(() => ({ task_id: id, total: 0, findings: [] })),
      ]);
      setTask(taskRes);
      setEvents(eventsRes.events);
      setFindings(findingsRes.findings);
      return taskRes;
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return null;
      setError(err instanceof Error ? err.message : 'Failed to load task telemetry');
      return null;
    }
  }, []);

  // Polling loop for active tasks
  useEffect(() => {
    if (!taskId) return;

    setIsLoading(true);
    setError(null);

    const controller = new AbortController();

    const poll = async () => {
      if (document.hidden) {
        pollingTimerRef.current = setTimeout(() => {
          void poll();
        }, 1000);
        return;
      }

      const currentTask = await loadTaskData(taskId, controller.signal);
      setIsLoading(false);

      if (currentTask && !TERMINAL_STATES.has(currentTask.current_state)) {
        // Schedule next poll every 1000ms while task is active
        pollingTimerRef.current = setTimeout(() => {
          void poll();
        }, 1000);
      }
    };

    void poll();

    return () => {
      controller.abort();
      if (pollingTimerRef.current) {
        clearTimeout(pollingTimerRef.current);
        pollingTimerRef.current = null;
      }
    };
  }, [taskId, loadTaskData]);

  const handleCopyTaskId = () => {
    if (!task) return;
    void navigator.clipboard.writeText(task.task_id);
    setCopiedId(true);
    setTimeout(() => setCopiedId(false), 2000);
  };

  const handleEmergencyKill = async () => {
    if (!task) return;
    setIsKilling(true);
    setKillError(null);
    try {
      const updated = await killTask(task.task_id);
      setTask(updated);
      setKillModalOpen(false);
      // Reload events to capture TASK_KILLED and KILL_SWITCH_ACTIVATED
      void loadTaskData(task.task_id);
    } catch (err) {
      setKillError(err instanceof Error ? err.message : 'Kill switch activation failed');
    } finally {
      setIsKilling(false);
    }
  };

  const isTerminal = task ? TERMINAL_STATES.has(task.current_state) : false;
  const isWaitingApproval = task?.current_state === 'WAITING_APPROVAL';

  // Live 1-second elapsed timer while mission is active
  useEffect(() => {
    if (!task || isTerminal) {
      if (task?.created_at && task?.completed_at) {
        const start = Date.parse(task.created_at);
        const end = Date.parse(task.completed_at);
        if (!Number.isNaN(start) && !Number.isNaN(end)) {
          setElapsedSeconds(Math.max(0, Math.floor((end - start) / 1000)));
        }
      }
      return;
    }
    const updateElapsed = () => {
      const start = Date.parse(task.created_at);
      if (!Number.isNaN(start)) {
        setElapsedSeconds(Math.max(0, Math.floor((Date.now() - start) / 1000)));
      } else {
        setElapsedSeconds((prev) => prev + 1);
      }
    };
    updateElapsed();
    const intervalId = setInterval(updateElapsed, 1000);
    return () => clearInterval(intervalId);
  }, [task, isTerminal]);

  if (!taskId) {
    return (
      <div className="rounded-lg border border-zinc-800 bg-[#0f1318] p-12 text-center text-zinc-400 font-mono text-xs">
        <p>No active mission selected. Launch a research mission from the Command Centre.</p>
      </div>
    );
  }

  const formatElapsed = (secs: number) => {
    const mins = Math.floor(secs / 60);
    const rem = secs % 60;
    return `${String(mins).padStart(2, '0')}:${String(rem).padStart(2, '0')}`;
  };

  const getLiveStepLabel = (): string => {
    if (!task) return 'Initializing mission...';
    const lastEvt = events.length > 0 ? events[events.length - 1] : null;
    if (lastEvt?.event_type === 'ACTION_STARTED') {
      const actType = String(lastEvt.data.action_type || '');
      const target = String(lastEvt.data.target || '');
      if (actType === 'NAVIGATE' && target) {
        try {
          const host = new URL(target).hostname;
          return `Navigating to ${host}...`;
        } catch {
          return `Navigating to ${target}...`;
        }
      }
      if (actType === 'CLICK') return 'Interacting with page element...';
      if (actType === 'SCREENSHOT') return 'Capturing viewport screenshot...';
    }
    switch (task.current_state) {
      case 'VALIDATING':
        return 'Validating research objective & safety constraints...';
      case 'PLANNING':
        return 'Formulating structured research plan with Gemini...';
      case 'POLICY_CHECK':
        return 'Selecting next action & verifying security policy...';
      case 'EXECUTING':
        return 'Executing browser action in Playwright Chromium...';
      case 'OBSERVING':
        return 'Inspecting DOM & extracting verbatim evidence...';
      case 'RECOVERING':
        return 'Recovering from transient page error...';
      case 'WAITING_APPROVAL':
        return 'Paused — awaiting operator security approval...';
      case 'REPORTING':
        return 'Verifying evidence & synthesizing final report...';
      default:
        return `Executing (${task.current_state})...`;
    }
  };

  // Extract latest observation from latest ACTION_COMPLETED event
  let latestUrl: string | null = null;
  let latestTitle: string | null = null;
  let latestScreenshotUrl: string | null = null;

  for (let i = events.length - 1; i >= 0; i--) {
    const d = events[i].data;
    if (!latestUrl && d.url) latestUrl = String(d.url);
    if (!latestTitle && d.title) latestTitle = String(d.title);
    if (!latestScreenshotUrl && d.screenshot_url) latestScreenshotUrl = String(d.screenshot_url);
    if (latestUrl && latestTitle && latestScreenshotUrl) break;
  }

  return (
    <div className="space-y-6 animate-in fade-in duration-200">
      {/* Header Bar */}
      <div className="border-b border-zinc-800 pb-5 flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 font-mono text-xs text-lime-400 uppercase tracking-widest font-semibold">
            <span>Autonomous Execution Console</span>
          </div>
          <div className="mt-1 flex items-center gap-3 flex-wrap">
            <h1 className="text-xl sm:text-2xl font-bold font-sans text-zinc-100">
              Live Mission Monitor
            </h1>
            {task && <StatusBadge type="state" value={task.current_state} size="md" />}
          </div>
          {task && (
            <p className="mt-1.5 text-xs text-zinc-300 font-sans max-w-3xl leading-relaxed">
              {task.objective}
            </p>
          )}
        </div>

        {/* Task Selector & Emergency Kill Controls */}
        <div className="flex items-center gap-2.5">
          {availableTasks.length > 1 && (
            <select
              value={taskId}
              onChange={(e) => onSelectTask(e.target.value)}
              className="h-8 rounded border border-zinc-700 bg-zinc-900 px-2.5 text-xs font-mono text-zinc-200 focus:outline-none focus:border-zinc-500"
            >
              {availableTasks.map((t) => (
                <option key={t.task_id} value={t.task_id}>
                  {t.task_id.slice(0, 10)}... [{t.current_state}]
                </option>
              ))}
            </select>
          )}

          {/* Emergency Kill Switch Button */}
          {!isTerminal && (
            <button
              type="button"
              onClick={() => setKillModalOpen(true)}
              className="inline-flex items-center gap-1.5 rounded border border-rose-500/50 bg-rose-950/40 px-3.5 py-1.5 text-xs font-mono font-bold text-rose-300 hover:bg-rose-900/50 hover:border-rose-400 shadow-[0_0_12px_rgba(244,63,94,0.15)] transition"
            >
              <StopIcon className="h-3.5 w-3.5 text-rose-400" />
              <span>EMERGENCY KILL</span>
            </button>
          )}

          {isTerminal && (
            <button
              type="button"
              onClick={() => onSelectReport(taskId)}
              className="inline-flex items-center gap-1.5 rounded border border-lime-500/40 bg-lime-950/30 px-3.5 py-1.5 text-xs font-mono font-bold text-lime-300 hover:bg-lime-900/40 transition"
            >
              <FileTextIcon className="h-3.5 w-3.5 text-lime-400" />
              <span>View Report →</span>
            </button>
          )}
        </div>
      </div>

      {/* Live Activity Pulse Bar */}
      {task && !isTerminal && (
        <div className="flex items-center justify-between gap-4 rounded border border-lime-500/30 bg-lime-950/20 px-4 py-2 font-mono text-xs">
          <div className="flex items-center gap-2.5 min-w-0">
            <span className="relative flex h-2.5 w-2.5 shrink-0">
              <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-lime-400 opacity-75" />
              <span className="relative inline-flex rounded-full h-2.5 w-2.5 bg-lime-400" />
            </span>
            <span className="text-lime-300 font-medium truncate">{getLiveStepLabel()}</span>
          </div>
          <div className="flex items-center gap-2 shrink-0 text-zinc-300">
            <span className="text-zinc-500 uppercase text-[10px]">Elapsed</span>
            <span className="font-bold tabular-nums text-lime-400">{formatElapsed(elapsedSeconds)}</span>
          </div>
        </div>
      )}

      {/* Task Meta Bar */}
      {task && (
        <div className="flex items-center justify-between gap-4 rounded border border-zinc-800 bg-[#0f1318] px-4 py-2.5 font-mono text-xs">
          <div className="flex items-center gap-2">
            <span className="text-zinc-400">TASK ID:</span>
            <span className="text-zinc-200 font-bold select-all">{task.task_id}</span>
            <button
              type="button"
              onClick={handleCopyTaskId}
              className="text-zinc-400 hover:text-zinc-200 transition"
              title="Copy Task ID"
            >
              <CopyIcon className="h-3.5 w-3.5" />
            </button>
            {copiedId && <span className="text-[10px] text-lime-400">Copied!</span>}
          </div>

          <div className="flex items-center gap-3 text-zinc-400 text-[11px]">
            <span>Started: {new Date(task.created_at).toLocaleTimeString()}</span>
            {task.completed_at && (
              <>
                <span>·</span>
                <span>Finished: {new Date(task.completed_at).toLocaleTimeString()}</span>
              </>
            )}
            <span>·</span>
            <span>Status: {task.status.toUpperCase()}</span>
            <span>·</span>
            <button
              type="button"
              onClick={handleExportTrace}
              disabled={isExportingTrace}
              className="inline-flex items-center gap-1 rounded border border-zinc-800 bg-zinc-900 px-2 py-0.5 text-[10px] font-mono text-zinc-300 hover:text-white hover:border-zinc-700 transition disabled:opacity-50"
              title="Download structured execution trace"
            >
              <DownloadIcon className="h-3 w-3 text-lime-400" />
              <span>{isExportingTrace ? 'Exporting...' : 'Trace'}</span>
            </button>
          </div>
        </div>
      )}

      {/* WAITING_APPROVAL Alert Banner */}
      {isWaitingApproval && (
        <div className="rounded-lg border border-amber-500/50 bg-amber-950/30 p-4 shadow-[0_0_20px_rgba(245,158,11,0.1)] flex items-center justify-between gap-4 animate-pulse">
          <div className="flex items-center gap-3">
            <ShieldAlertIcon className="h-5 w-5 text-amber-400 shrink-0" />
            <div>
              <h4 className="text-sm font-bold font-mono text-amber-300 uppercase">
                Operator Approval Required
              </h4>
              <p className="mt-0.5 text-xs text-amber-200/90 font-sans">
                A sensitive operation was intercepted by the Permission Engine. Execution is paused awaiting your authorization.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onSelectApprovals}
            className="rounded bg-amber-400 px-4 py-1.5 text-xs font-mono font-bold text-zinc-950 hover:bg-amber-300 transition shrink-0"
          >
            Review Approvals →
          </button>
        </div>
      )}

      {/* Error alert if any */}
      {error && (
        <div className="rounded border border-rose-500/40 bg-rose-950/30 p-3 text-xs font-mono text-rose-300">
          {error}
        </div>
      )}

      {/* Telemetry Metric Cards */}
      {task && <TelemetryCards task={task} />}

      {/* Dual Column Workspace */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 min-h-[580px]">
        {/* Left Column: Timeline Events (7 cols) */}
        <div className="lg:col-span-7 h-full">
          <ExecutionTimeline events={events} isLoading={isLoading} />
        </div>

        {/* Right Column: Viewport & Findings Stream (5 cols) */}
        <div className="lg:col-span-5 h-full">
          <ObservationViewer
            currentUrl={latestUrl}
            currentTitle={latestTitle}
            latestScreenshotUrl={latestScreenshotUrl}
            findings={findings}
            isTerminal={isTerminal}
            onViewReport={() => onSelectReport(taskId)}
          />
        </div>
      </div>

      {/* Emergency Kill Confirmation Modal */}
      <Modal
        isOpen={killModalOpen}
        onClose={() => setKillModalOpen(false)}
        title="ARM EMERGENCY KILL SWITCH"
        subtitle={`Task ID: ${taskId}`}
      >
        <div className="space-y-4 font-mono text-xs">
          <div className="rounded border border-rose-500/30 bg-rose-950/40 p-3 text-rose-200 font-sans">
            <p className="font-semibold text-rose-300">Warning: Unrecoverable Abort</p>
            <p className="mt-1 text-xs">
              Activating the backend kill switch forcefully closes the active Chromium session, aborts any pending navigation or click, flushes and cancels in-flight approvals, and permanently transitions this task to CANCELLED.
            </p>
          </div>

          {killError && (
            <div className="rounded border border-rose-500/40 bg-rose-950/50 p-2 text-rose-300 text-[11px]">
              {killError}
            </div>
          )}

          <div className="flex items-center justify-end gap-2 border-t border-zinc-800 pt-3">
            <button
              type="button"
              onClick={() => setKillModalOpen(false)}
              className="rounded border border-zinc-700 bg-zinc-800 px-3 py-1.5 text-zinc-300 hover:text-white"
              disabled={isKilling}
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={handleEmergencyKill}
              disabled={isKilling}
              className="rounded bg-rose-600 px-4 py-1.5 font-bold text-white hover:bg-rose-500 transition shadow-[0_0_15px_rgba(244,63,94,0.3)]"
            >
              {isKilling ? 'Killing Task...' : 'CONFIRM IMMEDIATE KILL'}
            </button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
