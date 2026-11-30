import { useState, useEffect, useCallback } from 'react';
import type {
  ComparisonMatrixEntry,
  ContradictionRecord,
  MissingData,
  ResearchFinding,
  ResearchReport,
  SourceRecord,
} from '../types/research';
import type { TaskResponse } from '../types/agent';
import { getTaskReport } from '../services/researchService';
import { listTasks, getTaskTrace } from '../services/agentService';
import { StatusBadge } from '../components/common/StatusBadge';
import { ComparisonMatrix } from '../components/reports/ComparisonMatrix';
import { FindingsList } from '../components/reports/FindingsList';
import { SourcesTable } from '../components/reports/SourcesTable';
import { DiscrepanciesViewer } from '../components/reports/DiscrepanciesViewer';
import { FileTextIcon, CopyIcon, RefreshIcon, EyeIcon, DownloadIcon } from '../components/common/Icons';

interface ResearchReportProps {
  taskId: string | null;
  onSelectTask: (taskId: string) => void;
  onSelectMission: (taskId: string) => void;
}

export function ResearchReportView({
  taskId,
  onSelectTask,
  onSelectMission,
}: ResearchReportProps) {
  const [report, setReport] = useState<ResearchReport | null>(null);
  const [availableTasks, setAvailableTasks] = useState<TaskResponse[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copyFeedback, setCopyFeedback] = useState<string | null>(null);
  const [isExportingTrace, setIsExportingTrace] = useState(false);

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

  // Fetch recent tasks for the report switcher
  useEffect(() => {
    const controller = new AbortController();
    listTasks(20, 0, controller.signal)
      .then((res) => {
        setAvailableTasks(res.tasks);
        if (!taskId && res.tasks.length > 0) {
          onSelectTask(res.tasks[0].task_id);
        }
      })
      .catch(() => {});
    return () => controller.abort();
  }, [taskId, onSelectTask]);

  const loadReport = useCallback(async (id: string, signal?: AbortSignal) => {
    setIsLoading(true);
    setError(null);
    try {
      const res = await getTaskReport(id, signal);
      setReport(res.report || null);
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      setError(err instanceof Error ? err.message : 'Failed to load research report');
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!taskId) return;
    const controller = new AbortController();
    void loadReport(taskId, controller.signal);
    return () => controller.abort();
  }, [taskId, loadReport]);

  const handleCopyMarkdown = () => {
    if (!report) return;

    let md = `# Research Report: ${report.topic}\n\n`;
    md += `**Objective**: ${report.objective}\n`;
    md += `**Status**: ${report.completion_status.toUpperCase()}\n`;
    md += `**Generated**: ${new Date(report.generated_at).toISOString()}\n\n`;
    md += `## Executive Summary\n\n${report.executive_summary}\n\n`;

    if (report.comparison_matrix.length > 0) {
      md += `## Comparison Matrix\n\n`;
      const allKeys: string[] = Array.from(
        new Set(report.comparison_matrix.flatMap((m: ComparisonMatrixEntry) => Object.keys(m.fields)))
      );
      md += `| Entity | ${allKeys.join(' | ')} |\n`;
      md += `| --- | ${allKeys.map(() => '---').join(' | ')} |\n`;
      report.comparison_matrix.forEach((row: ComparisonMatrixEntry) => {
        const values = allKeys.map((k: string) => row.fields[k] || (row.missing_fields.includes(k) ? '*(Not Stated)*' : '—'));
        md += `| **${row.entity_name}** | ${values.join(' | ')} |\n`;
      });
      md += `\n`;
    }

    if (report.findings.length > 0) {
      md += `## Findings & Evidence\n\n`;
      report.findings.forEach((f: ResearchFinding) => {
        md += `- **${f.entity_name}** (${f.field_name}): ${f.value} [${f.verification_status.toUpperCase()}]\n`;
        md += `  > "${f.verbatim_quote}"\n\n`;
      });
    }

    if (report.missing_data.length > 0) {
      md += `## Missing Data\n\n`;
      report.missing_data.forEach((m: MissingData) => {
        md += `- **${m.entity_name}** (${m.field_name}): ${m.reason}\n`;
      });
      md += `\n`;
    }

    if (report.contradictions.length > 0) {
      md += `## Cross-Source Contradictions\n\n`;
      report.contradictions.forEach((c: ContradictionRecord) => {
        md += `- **${c.entity_name}** (${c.field_name}): ${c.description} (Values: ${c.conflicting_values.join(', ')})\n`;
      });
      md += `\n`;
    }

    if (report.sources.length > 0) {
      md += `## Cited Sources\n\n`;
      report.sources.forEach((s: SourceRecord) => {
        md += `- [${s.title || s.canonical_url}](${s.canonical_url}) (${s.visit_count} visits, ${(s.reliability_score * 100).toFixed(0)}% reliability)\n`;
      });
    }

    void navigator.clipboard.writeText(md);
    setCopyFeedback('Report copied as Markdown!');
    setTimeout(() => setCopyFeedback(null), 2500);
  };

  const handleExportJson = () => {
    if (!report) return;
    const blob = new Blob([JSON.stringify(report, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `browsex_report_${report.task_id}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (!taskId) {
    return (
      <div className="rounded-lg border border-zinc-800 bg-[#0f1318] p-12 text-center text-zinc-400 font-mono text-xs">
        <p>No research report selected. Choose a task from Task History or launch a mission.</p>
      </div>
    );
  }

  return (
    <div className="space-y-8 animate-in fade-in duration-200">
      {/* Header and Switcher */}
      <div className="border-b border-zinc-800 pb-5 flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 font-mono text-xs text-lime-400 uppercase tracking-widest font-semibold">
            <span>Synthesized Intelligence Brief</span>
          </div>
          <div className="mt-1 flex items-center gap-3 flex-wrap">
            <h1 className="text-xl sm:text-2xl font-bold font-sans text-zinc-100">
              {report?.topic ? `Research Report: ${report.topic}` : 'Research Report'}
            </h1>
            {report && <StatusBadge type="completion" value={report.completion_status} size="md" />}
          </div>
          {report && (
            <p className="mt-1.5 text-xs text-zinc-300 font-sans max-w-3xl leading-relaxed">
              {report.objective}
            </p>
          )}
        </div>

        {/* Task selector & Actions */}
        <div className="flex items-center gap-2.5 flex-wrap">
          {availableTasks.length > 0 && (
            <select
              value={taskId}
              onChange={(e) => onSelectTask(e.target.value)}
              className="h-8 rounded border border-zinc-700 bg-zinc-900 px-2.5 text-xs font-mono text-zinc-200 focus:outline-none focus:border-zinc-500"
            >
              {availableTasks.map((t) => (
                <option key={t.task_id} value={t.task_id}>
                  {t.task_id.slice(0, 10)}... [{t.status.toUpperCase()}]
                </option>
              ))}
            </select>
          )}

          <button
            type="button"
            onClick={() => onSelectMission(taskId)}
            className="inline-flex items-center gap-1.5 rounded border border-zinc-700 bg-zinc-800 px-3 py-1.5 text-xs font-mono text-zinc-200 hover:bg-zinc-700 transition"
          >
            <EyeIcon className="h-3.5 w-3.5 text-lime-400" />
            <span>View Live Mission</span>
          </button>

          {report && (
            <>
              <button
                type="button"
                onClick={handleCopyMarkdown}
                className="inline-flex items-center gap-1.5 rounded border border-zinc-800 bg-zinc-900 px-3 py-1.5 text-xs font-mono text-zinc-300 hover:text-white hover:border-zinc-600 transition"
                title="Copy report formatted as Markdown"
              >
                <CopyIcon className="h-3.5 w-3.5" />
                <span>Copy MD</span>
              </button>
              <button
                type="button"
                onClick={handleExportJson}
                className="inline-flex items-center gap-1.5 rounded border border-zinc-800 bg-zinc-900 px-3 py-1.5 text-xs font-mono text-zinc-300 hover:text-white hover:border-zinc-600 transition"
                title="Export report as JSON"
              >
                <FileTextIcon className="h-3.5 w-3.5" />
                <span>Export JSON</span>
              </button>
              <button
                type="button"
                onClick={handleExportTrace}
                disabled={isExportingTrace}
                className="inline-flex items-center gap-1.5 rounded border border-zinc-800 bg-zinc-900 px-3 py-1.5 text-xs font-mono text-zinc-300 hover:text-white hover:border-zinc-600 transition disabled:opacity-50"
                title="Export full execution trace JSON"
              >
                <DownloadIcon className="h-3.5 w-3.5 text-lime-400" />
                <span>{isExportingTrace ? 'Exporting...' : 'Export Trace'}</span>
              </button>
            </>
          )}
        </div>
      </div>

      {copyFeedback && (
        <div className="rounded border border-lime-500/40 bg-lime-950/30 p-2.5 text-xs font-mono text-lime-300">
          ✓ {copyFeedback}
        </div>
      )}

      {error && (
        <div className="rounded border border-rose-500/40 bg-rose-950/30 p-3 text-xs font-mono text-rose-300">
          {error}
        </div>
      )}

      {isLoading ? (
        <div className="rounded-lg border border-zinc-800 bg-[#0f1318] p-12 text-center text-zinc-400 font-mono text-xs">
          <RefreshIcon className="h-5 w-5 animate-spin mx-auto mb-2 text-lime-400" />
          <span>Synthesizing report from verified research database...</span>
        </div>
      ) : !report ? (
        <div className="rounded-lg border border-zinc-800 bg-[#0f1318] p-12 text-center text-zinc-400 font-mono text-xs">
          <p>No finalized report available for this task yet.</p>
          <p className="mt-1 text-[11px] text-zinc-400">
            If the mission is active, the report is compiled upon reaching the REPORTING phase.
          </p>
        </div>
      ) : (
        <div className="space-y-6">
          {/* Executive Summary Card */}
          <div className="rounded-lg border border-zinc-800 bg-[#0f1318] p-6">
            <div className="flex items-center gap-2 border-b border-zinc-800 pb-3 mb-4">
              <FileTextIcon className="h-4 w-4 text-lime-400" />
              <h2 className="text-sm font-semibold font-mono text-zinc-100 uppercase tracking-wider">
                Executive Summary
              </h2>
            </div>
            <div className="prose prose-invert max-w-none text-zinc-200 font-sans text-sm leading-relaxed whitespace-pre-line">
              {report.executive_summary}
            </div>
          </div>

          {/* Multi-Entity Comparison Matrix */}
          <ComparisonMatrix matrix={report.comparison_matrix} />

          {/* Discrepancies & Missing Information */}
          <DiscrepanciesViewer
            missingData={report.missing_data}
            contradictions={report.contradictions}
          />

          {/* Verified Findings List */}
          <FindingsList findings={report.findings} />

          {/* Cited Canonical Sources */}
          <SourcesTable sources={report.sources} />
        </div>
      )}
    </div>
  );
}
