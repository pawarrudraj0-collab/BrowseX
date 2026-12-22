import { useState, useEffect, useCallback } from 'react';
import type { TaskResponse } from '../types/agent';
import { listTasks, killTask } from '../services/agentService';
import { StatusBadge } from '../components/common/StatusBadge';
import { SearchIcon, RefreshIcon, EyeIcon, FileTextIcon, StopIcon } from '../components/common/Icons';

interface TaskHistoryProps {
  onSelectMission: (taskId: string) => void;
  onSelectReport: (taskId: string) => void;
}

export function TaskHistory({ onSelectMission, onSelectReport }: TaskHistoryProps) {
  const [tasks, setTasks] = useState<TaskResponse[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [filterStatus, setFilterStatus] = useState<string>('all');
  const [searchQuery, setSearchQuery] = useState('');

  const fetchTasks = useCallback(async (signal?: AbortSignal) => {
    setIsLoading(true);
    setError(null);
    try {
      const res = await listTasks(50, 0, signal);
      setTasks(res.tasks);
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      setError(err instanceof Error ? err.message : 'Failed to retrieve task history');
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void fetchTasks(controller.signal);
    return () => controller.abort();
  }, [fetchTasks]);

  const handleKill = async (taskId: string) => {
    try {
      await killTask(taskId);
      void fetchTasks();
    } catch (err) {
      setError(`Kill failed: ${err instanceof Error ? err.message : 'Unknown error'}`);
    }
  };

  const filteredTasks = tasks.filter((t) => {
    if (filterStatus !== 'all' && t.status !== filterStatus) {
      return false;
    }
    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase();
      return (
        t.task_id.toLowerCase().includes(q) ||
        t.objective.toLowerCase().includes(q) ||
        t.current_state.toLowerCase().includes(q)
      );
    }
    return true;
  });

  return (
    <div className="space-y-6 animate-in fade-in duration-200">
      {/* Header */}
      <div className="border-b border-zinc-800 pb-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 font-mono text-xs text-lime-400 uppercase tracking-widest font-semibold">
            <span>Audit Trail & Mission Archive</span>
          </div>
          <h1 className="mt-1 text-2xl font-bold font-sans text-zinc-100">
            Task History
          </h1>
          <p className="mt-1 text-xs text-zinc-400 font-sans">
            Chronological log of all autonomous research missions stored with WAL persistence.
          </p>
        </div>

        <button
          type="button"
          onClick={() => void fetchTasks()}
          disabled={isLoading}
          className="inline-flex items-center gap-1.5 rounded border border-zinc-700 bg-zinc-800 px-3 py-1.5 text-xs font-mono text-zinc-300 hover:text-white transition self-start sm:self-auto"
        >
          <RefreshIcon className={`h-3.5 w-3.5 ${isLoading ? 'animate-spin' : ''}`} />
          <span>Refresh List</span>
        </button>
      </div>

      {/* Filter and Search Bar */}
      <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3 bg-[#0f1318] border border-zinc-800 rounded-lg p-3">
        <div className="relative flex-1">
          <SearchIcon className="h-4 w-4 absolute left-3 top-1/2 -translate-y-1/2 text-zinc-400" />
          <input
            type="text"
            placeholder="Search tasks by objective, ID, or state..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="w-full h-8 pl-9 pr-3 rounded border border-zinc-700 bg-zinc-950 text-xs text-zinc-200 placeholder-zinc-400 focus:outline-none focus:border-lime-500 font-mono"
          />
        </div>

        <div className="flex items-center gap-2">
          <span className="text-xs font-mono text-zinc-400">Filter:</span>
          <select
            value={filterStatus}
            onChange={(e) => setFilterStatus(e.target.value)}
            className="h-8 rounded border border-zinc-700 bg-zinc-900 px-2.5 text-xs font-mono text-zinc-200 focus:outline-none focus:border-zinc-500"
          >
            <option value="all">All Statuses ({tasks.length})</option>
            <option value="active">Active Only</option>
            <option value="completed">Completed Only</option>
            <option value="partial">Partial Only</option>
            <option value="failed">Failed Only</option>
            <option value="blocked">Blocked Only</option>
            <option value="cancelled">Cancelled Only</option>
          </select>
        </div>
      </div>

      {error && (
        <div className="rounded border border-rose-500/40 bg-rose-950/30 p-3 text-xs font-mono text-rose-300">
          {error}
        </div>
      )}

      {/* Tasks Table */}
      <div className="rounded-lg border border-zinc-800 bg-[#0f1318] overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left font-mono text-xs border-collapse">
            <thead>
              <tr className="border-b border-zinc-800 bg-zinc-950/60 text-zinc-400 uppercase text-[10px] tracking-wider">
                <th className="py-3 px-4">State & Status</th>
                <th className="py-3 px-4">Research Objective</th>
                <th className="py-3 px-4">Progress / Metrics</th>
                <th className="py-3 px-4">Timeline</th>
                <th className="py-3 px-4 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-800/80">
              {filteredTasks.length === 0 ? (
                <tr>
                  <td colSpan={5} className="py-12 text-center text-zinc-400">
                    {isLoading ? 'Loading task records...' : 'No tasks match the selected filters.'}
                  </td>
                </tr>
              ) : (
                filteredTasks.map((t) => (
                  <tr key={t.task_id} className="hover:bg-zinc-900/30 transition">
                    {/* Status & State */}
                    <td className="py-3.5 px-4 whitespace-nowrap">
                      <div className="space-y-1">
                        <StatusBadge type="state" value={t.current_state} size="sm" />
                        <div className="text-[10px] text-zinc-400">ID: {t.task_id.slice(0, 12)}...</div>
                      </div>
                    </td>

                    {/* Objective */}
                    <td className="py-3.5 px-4 max-w-md">
                      <p className="font-sans text-xs text-zinc-200 line-clamp-2" title={t.objective}>
                        {t.objective}
                      </p>
                      {t.error_summary && (
                        <p className="mt-1 text-[11px] text-rose-400/90 truncate" title={t.error_summary}>
                          Error: {t.error_summary}
                        </p>
                      )}
                    </td>

                    {/* Metrics */}
                    <td className="py-3.5 px-4 whitespace-nowrap text-zinc-300">
                      <div>
                        Steps: <span className="text-zinc-100 font-bold">{t.progress.completed_steps}/{t.progress.total_steps}</span>
                      </div>
                      <div className="text-[11px] text-zinc-400">
                        {t.progress.executed_actions} actions · {t.progress.visited_urls.length} sources
                      </div>
                    </td>

                    {/* Timeline */}
                    <td className="py-3.5 px-4 whitespace-nowrap text-zinc-400 text-[11px]">
                      <div>{new Date(t.created_at).toLocaleDateString([], { month: 'short', day: 'numeric' })}</div>
                      <div>{new Date(t.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}</div>
                    </td>

                    {/* Actions */}
                    <td className="py-3.5 px-4 text-right whitespace-nowrap">
                      <div className="flex items-center justify-end gap-1.5">
                        <button
                          type="button"
                          onClick={() => onSelectMission(t.task_id)}
                          className="inline-flex items-center gap-1 rounded border border-zinc-700 bg-zinc-800 px-2.5 py-1 text-xs text-zinc-200 hover:bg-zinc-700 hover:text-white transition"
                          title="View live mission details"
                        >
                          <EyeIcon className="h-3 w-3 text-lime-400" />
                          <span>Mission</span>
                        </button>
                        <button
                          type="button"
                          onClick={() => onSelectReport(t.task_id)}
                          className="inline-flex items-center gap-1 rounded border border-zinc-800 bg-zinc-900 px-2.5 py-1 text-xs text-zinc-400 hover:text-zinc-200 hover:border-zinc-700 transition"
                          title="View research report"
                        >
                          <FileTextIcon className="h-3 w-3" />
                          <span>Report</span>
                        </button>
                        {t.status === 'active' && (
                          <button
                            type="button"
                            onClick={() => void handleKill(t.task_id)}
                            className="inline-flex items-center gap-1 rounded border border-rose-500/40 bg-rose-950/30 px-2 py-1 text-xs text-rose-300 hover:bg-rose-900/50 transition"
                            title="Activate kill switch"
                          >
                            <StopIcon className="h-3 w-3" />
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
