import type { ContradictionRecord, MissingData } from '../../types/research';
import { AlertTriangleIcon, AlertCircleIcon } from '../common/Icons';

interface DiscrepanciesViewerProps {
  missingData: MissingData[];
  contradictions: ContradictionRecord[];
}

export function DiscrepanciesViewer({ missingData, contradictions }: DiscrepanciesViewerProps) {
  if (missingData.length === 0 && contradictions.length === 0) {
    return null;
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
      {/* Explicit Missing Data Section */}
      <div className="rounded-lg border border-zinc-800 bg-[#0f1318] p-5">
        <div className="flex items-center gap-2 border-b border-zinc-800 pb-3">
          <AlertTriangleIcon className="h-4 w-4 text-amber-400" />
          <h4 className="text-sm font-semibold font-mono text-zinc-100 uppercase tracking-wider">
            Explicit Missing Criteria ({missingData.length})
          </h4>
        </div>
        <p className="mt-2 text-xs text-zinc-400 font-sans">
          Information required by the research plan that was absent from the observed pages. BrowseX never fabricates or assumes missing values.
        </p>

        <div className="mt-4 space-y-2.5 max-h-72 overflow-y-auto pr-1">
          {missingData.length === 0 ? (
            <p className="text-xs font-mono text-zinc-400 py-4 text-center">
              All planned criteria were successfully located and extracted.
            </p>
          ) : (
            missingData.map((m) => (
              <div
                key={m.missing_id}
                className="rounded border border-amber-500/20 bg-amber-950/20 p-3 text-xs font-mono"
              >
                <div className="flex items-center gap-2">
                  <span className="font-bold text-zinc-200">{m.entity_name}</span>
                  <span className="text-zinc-400">/</span>
                  <span className="text-amber-300 font-medium">{m.field_name}</span>
                </div>
                <p className="mt-1 text-zinc-300 font-sans text-xs">
                  {m.reason}
                </p>
              </div>
            ))
          )}
        </div>
      </div>

      {/* Cross-Source Contradictions Section */}
      <div className="rounded-lg border border-zinc-800 bg-[#0f1318] p-5">
        <div className="flex items-center gap-2 border-b border-zinc-800 pb-3">
          <AlertCircleIcon className="h-4 w-4 text-purple-400" />
          <h4 className="text-sm font-semibold font-mono text-zinc-100 uppercase tracking-wider">
            Detected Discrepancies ({contradictions.length})
          </h4>
        </div>
        <p className="mt-2 text-xs text-zinc-400 font-sans">
          Contradictory evidence discovered across different web sources for the same entity and attribute.
        </p>

        <div className="mt-4 space-y-2.5 max-h-72 overflow-y-auto pr-1">
          {contradictions.length === 0 ? (
            <p className="text-xs font-mono text-zinc-400 py-4 text-center">
              No conflicting claims were identified across inspected sources.
            </p>
          ) : (
            contradictions.map((c) => (
              <div
                key={c.contradiction_id}
                className="rounded border border-purple-500/20 bg-purple-950/20 p-3 text-xs font-mono"
              >
                <div className="flex items-center gap-2">
                  <span className="font-bold text-zinc-200">{c.entity_name}</span>
                  <span className="text-zinc-400">/</span>
                  <span className="text-purple-300 font-medium">{c.field_name}</span>
                </div>
                <p className="mt-1.5 text-zinc-300 font-sans text-xs">
                  {c.description}
                </p>
                {c.conflicting_values.length > 0 && (
                  <div className="mt-2 flex items-center gap-1.5 flex-wrap">
                    <span className="text-[10px] text-zinc-400">Conflicting values:</span>
                    {c.conflicting_values.map((v, i) => (
                      <span key={i} className="rounded bg-zinc-800 px-1.5 py-0.5 text-[11px] text-zinc-200 border border-zinc-700">
                        {v}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
