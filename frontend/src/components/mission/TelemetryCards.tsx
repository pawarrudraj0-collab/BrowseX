import type { TaskResponse } from '../../types/agent';
import { LayersIcon, CompassIcon, ShieldCheckIcon, AlertTriangleIcon } from '../common/Icons';

interface TelemetryCardsProps {
  task: TaskResponse;
}

export function TelemetryCards({ task }: TelemetryCardsProps) {
  const { progress } = task;
  const stepPercent = progress.total_steps > 0
    ? Math.round((progress.completed_steps / progress.total_steps) * 100)
    : 0;

  return (
    <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
      {/* Steps Progress */}
      <div className="rounded-lg border border-zinc-800 bg-[#0f1318] p-4 flex flex-col justify-between">
        <div className="flex items-center justify-between text-zinc-400">
          <span className="text-xs font-mono uppercase tracking-wider">Research Steps</span>
          <LayersIcon className="h-4 w-4 text-zinc-400" />
        </div>
        <div className="mt-2">
          <div className="flex items-baseline gap-2">
            <span className="text-2xl font-bold font-mono text-zinc-100">
              {progress.completed_steps}
            </span>
            <span className="text-xs font-mono text-zinc-400">/ {progress.total_steps}</span>
            <span className="ml-auto text-xs font-mono font-medium text-lime-400">
              {stepPercent}%
            </span>
          </div>
          <div className="mt-2 h-1.5 w-full rounded-full bg-zinc-800 overflow-hidden">
            <div
              className="h-full bg-lime-400 transition-all duration-300"
              style={{ width: `${stepPercent}%` }}
            />
          </div>
        </div>
      </div>

      {/* Browser Actions */}
      <div className="rounded-lg border border-zinc-800 bg-[#0f1318] p-4 flex flex-col justify-between">
        <div className="flex items-center justify-between text-zinc-400">
          <span className="text-xs font-mono uppercase tracking-wider">Actions Executed</span>
          <CompassIcon className="h-4 w-4 text-zinc-400" />
        </div>
        <div className="mt-2">
          <div className="flex items-baseline gap-2">
            <span className="text-2xl font-bold font-mono text-zinc-100">
              {progress.executed_actions}
            </span>
            <span className="text-xs font-mono text-zinc-400">ops</span>
          </div>
          <p className="mt-1 text-[11px] font-mono text-zinc-400">
            Current Step: {progress.current_step_id || 'Initialising'}
          </p>
        </div>
      </div>

      {/* Visited Sources */}
      <div className="rounded-lg border border-zinc-800 bg-[#0f1318] p-4 flex flex-col justify-between">
        <div className="flex items-center justify-between text-zinc-400">
          <span className="text-xs font-mono uppercase tracking-wider">Sources Inspected</span>
          <ShieldCheckIcon className="h-4 w-4 text-zinc-400" />
        </div>
        <div className="mt-2">
          <div className="flex items-baseline gap-2">
            <span className="text-2xl font-bold font-mono text-zinc-100">
              {progress.visited_urls.length}
            </span>
            <span className="text-xs font-mono text-zinc-400">unique URLs</span>
          </div>
          <p className="mt-1 text-[11px] font-mono text-zinc-400 truncate">
            {progress.visited_urls.length > 0
              ? progress.visited_urls[progress.visited_urls.length - 1]
              : 'Awaiting navigation'}
          </p>
        </div>
      </div>

      {/* Recovery / Stability */}
      <div className="rounded-lg border border-zinc-800 bg-[#0f1318] p-4 flex flex-col justify-between">
        <div className="flex items-center justify-between text-zinc-400">
          <span className="text-xs font-mono uppercase tracking-wider">Recovery Actions</span>
          <AlertTriangleIcon className="h-4 w-4 text-zinc-400" />
        </div>
        <div className="mt-2">
          <div className="flex items-baseline gap-2">
            <span className="text-2xl font-bold font-mono text-zinc-100">
              {progress.recovery_count}
            </span>
            <span className="text-xs font-mono text-zinc-400">attempts</span>
          </div>
          <p className="mt-1 text-[11px] font-mono text-zinc-400">
            {progress.failed_steps > 0
              ? `${progress.failed_steps} failed steps`
              : 'Deterministic bounded recovery'}
          </p>
        </div>
      </div>
    </div>
  );
}
