import { useState, useEffect, useCallback } from 'react';
import type { CreateTaskRequest, TaskResponse } from '../types/agent';
import type { HealthResponse } from '../types/health';
import type { PlannerStatusResponse } from '../types/planner';
import { createTask, listTasks } from '../services/agentService';
import { getBackendStatus, getPlannerStatus } from '../services/healthService';
import { StatusBadge } from '../components/common/StatusBadge';
import { CompassIcon, PlayIcon, TerminalIcon, EyeIcon, FileTextIcon, RefreshIcon } from '../components/common/Icons';

interface CommandCentreProps {
  health: HealthResponse | null;
  planner: PlannerStatusResponse | null;
  onLaunchMission: (task: TaskResponse) => void;
  onSelectMission: (taskId: string) => void;
  onSelectReport: (taskId: string) => void;
  onRefreshTelemetry?: () => void;
  isRefreshing?: boolean;
}

const PRESET_OBJECTIVES = [
  {
    label: 'Python Online Courses',
    text: 'Find three suitable online courses for learning Python. Compare their duration, price, curriculum and beginner suitability. Prepare a comparison report.',
  },
  {
    label: 'Vector Database Comparison',
    text: 'Compare top three vector databases for Python: latency, memory overhead, scalability and open-source licensing. Prepare an evidence-backed report.',
  },
  {
    label: 'Cloud Serverless Platforms',
    text: 'Research top three cloud serverless computing providers: cold start latency, free tier compute allowances, and supported language runtimes.',
  },
];

export function CommandCentre({
  health,
  planner,
  onLaunchMission,
  onSelectMission,
  onSelectReport,
  onRefreshTelemetry,
  isRefreshing,
}: CommandCentreProps) {
  const [objective, setObjective] = useState('');
  const [sourceCount, setSourceCount] = useState<number>(3);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  const [recentTasks, setRecentTasks] = useState<TaskResponse[]>([]);
  const [isLoadingTasks, setIsLoadingTasks] = useState(false);
  const [tasksError, setTasksError] = useState<string | null>(null);

  const backendStatus = getBackendStatus(health);
  const plannerStatus = getPlannerStatus(planner);

  const fetchRecentTasks = useCallback(async (signal?: AbortSignal) => {
    setIsLoadingTasks(true);
    setTasksError(null);
    try {
      const res = await listTasks(10, 0, signal);
      setRecentTasks(res.tasks);
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      setTasksError(err instanceof Error ? err.message : 'Failed to fetch tasks');
    } finally {
      setIsLoadingTasks(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void fetchRecentTasks(controller.signal);
    return () => controller.abort();
  }, [fetchRecentTasks]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = objective.trim();
    if (trimmed.length < 5) {
      setSubmitError('Research objective must be at least 5 characters long.');
      return;
    }

    setIsSubmitting(true);
    setSubmitError(null);

    const payload: CreateTaskRequest = {
      objective: trimmed,
      preferred_source_count: sourceCount,
    };

    try {
      const newTask = await createTask(payload);
      onLaunchMission(newTask);
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : 'Failed to create research task');
      setIsSubmitting(false);
    }
  };

  const isFormDisabled = isSubmitting;

  return (
    <div className="space-y-8 animate-in fade-in duration-200">
      {/* Editorial Header */}
      <div className="border-b border-zinc-800 pb-6 flex flex-col md:flex-row md:items-end justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 font-mono text-xs text-lime-400 uppercase tracking-widest font-semibold">
            <span>Autonomous Research Operations</span>
          </div>
          <h1 className="mt-1 text-2xl sm:text-3xl font-bold tracking-tight text-zinc-100 font-sans">
            Command Centre
          </h1>
          <p className="mt-1.5 text-xs text-zinc-400 font-sans max-w-2xl leading-relaxed">
            Dispatch autonomous browser agents to navigate web targets, extract verbatim evidence,
            and compile ground-truth comparative intelligence reports.
          </p>
        </div>

        {/* Operational Telemetry Strip */}
        <div className="flex items-center gap-2 sm:gap-3 bg-[#0f1318] border border-zinc-800 rounded-lg p-2.5 font-mono text-xs flex-wrap">
          {/* Backend Engine Status */}
          <div className="flex items-center gap-2">
            <span
              className={`h-2 w-2 rounded-full ${
                backendStatus === 'READY'
                  ? 'bg-lime-400 shadow-[0_0_8px_rgba(163,230,53,0.6)]'
                  : backendStatus === 'DEGRADED'
                  ? 'bg-amber-400 shadow-[0_0_8px_rgba(251,191,36,0.5)]'
                  : 'bg-rose-500 animate-pulse'
              }`}
            />
            <span className="text-zinc-400 text-[11px]">ENGINE:</span>
            <span
              className={`font-semibold ${
                backendStatus === 'READY'
                  ? 'text-lime-300'
                  : backendStatus === 'DEGRADED'
                  ? 'text-amber-300'
                  : 'text-rose-400'
              }`}
            >
              {backendStatus}
            </span>
          </div>

          <span className="text-zinc-600">·</span>

          {/* Gemini Planner Status */}
          <div className="flex items-center gap-2">
            <span
              className={`h-2 w-2 rounded-full ${
                plannerStatus === 'READY'
                  ? 'bg-lime-400 shadow-[0_0_8px_rgba(163,230,53,0.6)]'
                  : plannerStatus === 'DEGRADED'
                  ? 'bg-amber-400 shadow-[0_0_8px_rgba(251,191,36,0.5)]'
                  : 'bg-rose-500'
              }`}
            />
            <span className="text-zinc-400 text-[11px]">PLANNER:</span>
            <span
              className={`font-semibold ${
                plannerStatus === 'READY'
                  ? 'text-lime-300'
                  : plannerStatus === 'DEGRADED'
                  ? 'text-amber-300'
                  : 'text-rose-400'
              }`}
            >
              {plannerStatus === 'READY'
                ? planner?.model
                : planner?.configured
                ? 'DEGRADED'
                : 'UNAVAILABLE'}
            </span>
          </div>

          {onRefreshTelemetry && (
            <>
              <span className="text-zinc-600">·</span>
              <button
                type="button"
                onClick={onRefreshTelemetry}
                title="Ping runtime services"
                className="text-zinc-400 hover:text-zinc-200 transition p-0.5 rounded hover:bg-zinc-800"
              >
                <RefreshIcon className={`h-3.5 w-3.5 ${isRefreshing ? 'animate-spin text-lime-400' : ''}`} />
              </button>
            </>
          )}
        </div>
      </div>

      {/* Main Research Formulation Section */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Left 2 Cols: Objective Form */}
        <div className="lg:col-span-2 rounded-lg border border-zinc-800 bg-[#0f1318] p-6 shadow-xl">
          <div className="flex items-center justify-between border-b border-zinc-800 pb-4 mb-5">
            <div className="flex items-center gap-2">
              <TerminalIcon className="h-4 w-4 text-lime-400" />
              <h2 className="text-sm font-semibold font-mono text-zinc-200 uppercase tracking-wider">
                Formulate Research Objective
              </h2>
            </div>
            <span className="text-[11px] font-mono text-zinc-400">
              {objective.length} / 2000 chars
            </span>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label htmlFor="objective-input" className="sr-only">
                Research Objective
              </label>
              <textarea
                id="objective-input"
                rows={5}
                disabled={isFormDisabled}
                value={objective}
                onChange={(e) => setObjective(e.target.value)}
                placeholder="Describe your research goal in natural language (e.g. Find three suitable online courses for learning Python. Compare their duration, price, curriculum and beginner suitability. Prepare a comparison report.)..."
                className="w-full rounded border border-zinc-700/80 bg-zinc-950 p-3.5 text-sm font-sans text-zinc-100 placeholder-zinc-400 focus:outline-none focus:border-lime-500 focus:ring-1 focus:ring-lime-500/50 transition leading-relaxed disabled:opacity-50"
              />
            </div>

            {/* Starter Presets Chips */}
            <div>
              <span className="text-[11px] font-mono text-zinc-400 uppercase tracking-wider block mb-2">
                Quick Starters:
              </span>
              <div className="flex flex-wrap gap-2">
                {PRESET_OBJECTIVES.map((preset) => (
                  <button
                    key={preset.label}
                    type="button"
                    disabled={isFormDisabled}
                    onClick={() => setObjective(preset.text)}
                    className="rounded border border-zinc-800 bg-zinc-900/60 px-2.5 py-1 text-xs font-mono text-zinc-300 hover:text-lime-300 hover:border-zinc-700 transition"
                  >
                    + {preset.label}
                  </button>
                ))}
              </div>
            </div>

            {/* Target Source Count Selector */}
            <div className="flex items-center justify-between border-t border-zinc-800/80 pt-4">
              <div className="flex items-center gap-3">
                <label htmlFor="source-count" className="text-xs font-mono text-zinc-400">
                  Target Sources:
                </label>
                <select
                  id="source-count"
                  value={sourceCount}
                  disabled={isFormDisabled}
                  onChange={(e) => setSourceCount(Number(e.target.value))}
                  className="rounded border border-zinc-700 bg-zinc-900 px-2.5 py-1 text-xs font-mono text-zinc-200 focus:outline-none focus:border-lime-500"
                >
                  {[1, 2, 3, 4, 5, 6, 8, 10].map((n) => (
                    <option key={n} value={n}>
                      {n} sources
                    </option>
                  ))}
                </select>
              </div>

              {/* Submit Launch Button */}
              <button
                type="submit"
                disabled={isFormDisabled || objective.trim().length === 0}
                className="inline-flex items-center gap-2 rounded bg-lime-400 px-5 py-2 text-xs font-mono font-bold text-zinc-950 shadow-[0_0_15px_rgba(163,230,53,0.25)] hover:bg-lime-300 transition disabled:cursor-not-allowed disabled:opacity-40"
              >
                {isSubmitting ? (
                  <>
                    <RefreshIcon className="h-3.5 w-3.5 animate-spin" />
                    <span>Planning Mission...</span>
                  </>
                ) : (
                  <>
                    <PlayIcon className="h-3.5 w-3.5" />
                    <span>Launch Mission →</span>
                  </>
                )}
              </button>
            </div>

            {submitError && (
              <div className="rounded border border-rose-500/40 bg-rose-950/30 p-3 text-xs font-mono text-rose-300">
                {submitError}
              </div>
            )}
          </form>
        </div>

        {/* Right 1 Col: Autonomous Architecture Overview */}
        <div className="rounded-lg border border-zinc-800 bg-[#0f1318] p-6 flex flex-col justify-between">
          <div>
            <div className="flex items-center gap-2 border-b border-zinc-800 pb-3 mb-4">
              <CompassIcon className="h-4 w-4 text-lime-400" />
              <h3 className="text-xs font-mono font-semibold uppercase tracking-wider text-zinc-200">
                Operation Pipeline
              </h3>
            </div>
            <ul className="space-y-3 font-mono text-xs text-zinc-400">
              <li className="flex items-start gap-2.5">
                <span className="font-bold text-lime-400">01</span>
                <div>
                  <span className="font-semibold text-zinc-200">Gemini Planning</span>
                  <p className="text-[11px] text-zinc-400">Structures criteria, queries, and target sources.</p>
                </div>
              </li>
              <li className="flex items-start gap-2.5">
                <span className="font-bold text-lime-400">02</span>
                <div>
                  <span className="font-semibold text-zinc-200">Chromium Automation</span>
                  <p className="text-[11px] text-zinc-400">Live navigation via Playwright in secure sandbox.</p>
                </div>
              </li>
              <li className="flex items-start gap-2.5">
                <span className="font-bold text-lime-400">03</span>
                <div>
                  <span className="font-semibold text-zinc-200">3-Tier Permission Gate</span>
                  <p className="text-[11px] text-zinc-400">Enforces ALLOWED, APPROVAL, and BLOCKED policies.</p>
                </div>
              </li>
              <li className="flex items-start gap-2.5">
                <span className="font-bold text-lime-400">04</span>
                <div>
                  <span className="font-semibold text-zinc-200">Evidence Grounding</span>
                  <p className="text-[11px] text-zinc-400">Zero-hallucination verification against verbatim text.</p>
                </div>
              </li>
            </ul>
          </div>

          <div className="mt-6 border-t border-zinc-800/80 pt-4 text-[11px] font-mono text-zinc-400">
            <span>Single-use SHA-256 tokens · Emergency Kill Switch Armed</span>
          </div>
        </div>
      </div>

      {/* Recent Missions Feed */}
      <div className="rounded-lg border border-zinc-800 bg-[#0f1318] overflow-hidden">
        <div className="border-b border-zinc-800 px-5 py-4 bg-zinc-900/40 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <h3 className="text-sm font-semibold font-mono text-zinc-100 uppercase tracking-wider">
              Recent Missions
            </h3>
            <span className="rounded bg-zinc-800 px-2 py-0.5 text-xs font-mono text-zinc-400">
              {recentTasks.length} missions
            </span>
          </div>
          <button
            type="button"
            onClick={() => void fetchRecentTasks()}
            disabled={isLoadingTasks}
            className="inline-flex items-center gap-1 rounded border border-zinc-800 px-2.5 py-1 text-xs font-mono text-zinc-400 hover:text-zinc-200 transition"
          >
            <RefreshIcon className={`h-3 w-3 ${isLoadingTasks ? 'animate-spin' : ''}`} />
            <span>Refresh</span>
          </button>
        </div>

        <div className="divide-y divide-zinc-800/80">
          {tasksError && (
            <div className="p-4 text-xs font-mono text-rose-300 bg-rose-950/20 border-b border-rose-500/20">
              {tasksError}
            </div>
          )}
          {recentTasks.length === 0 ? (
            <div className="py-12 text-center text-xs font-mono text-zinc-400">
              {isLoadingTasks ? 'Loading missions...' : 'No missions launched yet. Submit an objective above to start.'}
            </div>
          ) : (
            recentTasks.map((task) => (
              <div
                key={task.task_id}
                className="p-4 hover:bg-zinc-900/30 transition flex flex-col sm:flex-row sm:items-center justify-between gap-4 font-mono text-xs"
              >
                <div className="space-y-1.5 max-w-2xl">
                  <div className="flex items-center gap-2 flex-wrap">
                    <StatusBadge type="state" value={task.current_state} size="sm" />
                    <span className="text-[11px] text-zinc-400">ID: {task.task_id}</span>
                    <span className="text-zinc-600">·</span>
                    <span className="text-[11px] text-zinc-400">
                      {new Date(task.created_at).toLocaleString([], {
                        month: 'short',
                        day: 'numeric',
                        hour: '2-digit',
                        minute: '2-digit',
                      })}
                    </span>
                  </div>
                  <p className="font-sans text-xs text-zinc-200 line-clamp-2">
                    {task.objective}
                  </p>
                  <div className="flex items-center gap-3 text-[11px] text-zinc-400">
                    <span>
                      Steps: {task.progress.completed_steps}/{task.progress.total_steps}
                    </span>
                    <span>·</span>
                    <span>Actions: {task.progress.executed_actions}</span>
                    <span>·</span>
                    <span>Sources: {task.progress.visited_urls.length}</span>
                  </div>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  <button
                    type="button"
                    onClick={() => onSelectMission(task.task_id)}
                    className="inline-flex items-center gap-1.5 rounded border border-zinc-700 bg-zinc-800 px-3 py-1.5 text-xs text-zinc-200 hover:bg-zinc-700 transition"
                  >
                    <EyeIcon className="h-3.5 w-3.5 text-lime-400" />
                    <span>Live Mission</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => onSelectReport(task.task_id)}
                    className="inline-flex items-center gap-1.5 rounded border border-zinc-800 bg-zinc-900 px-3 py-1.5 text-xs text-zinc-400 hover:text-zinc-200 hover:border-zinc-700 transition"
                  >
                    <FileTextIcon className="h-3.5 w-3.5" />
                    <span>Report</span>
                  </button>
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
