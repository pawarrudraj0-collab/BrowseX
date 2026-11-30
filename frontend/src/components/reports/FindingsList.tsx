import { useState } from 'react';
import type { ResearchFinding } from '../../types/research';
import { StatusBadge } from '../common/StatusBadge';
import { SearchIcon, CheckCircleIcon } from '../common/Icons';

interface FindingsListProps {
  findings: ResearchFinding[];
}

export function FindingsList({ findings }: FindingsListProps) {
  const [filterStatus, setFilterStatus] = useState<string>('all');
  const [searchQuery, setSearchQuery] = useState<string>('');

  const filtered = findings.filter((f) => {
    if (filterStatus !== 'all' && f.verification_status !== filterStatus) {
      return false;
    }
    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase();
      return (
        f.entity_name.toLowerCase().includes(q) ||
        f.field_name.toLowerCase().includes(q) ||
        f.value.toLowerCase().includes(q) ||
        f.verbatim_quote.toLowerCase().includes(q)
      );
    }
    return true;
  });

  return (
    <div className="rounded-lg border border-zinc-800 bg-[#0f1318] overflow-hidden">
      <div className="border-b border-zinc-800 px-5 py-4 bg-zinc-900/40 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h3 className="text-sm font-semibold font-mono text-zinc-100 uppercase tracking-wider">
            Verified Findings & Evidence Traceability ({findings.length})
          </h3>
          <p className="mt-0.5 text-xs text-zinc-400">
            Every reported claim is anchored to an exact substring in the visible web document.
          </p>
        </div>

        {/* Filter controls */}
        <div className="flex items-center gap-2">
          <div className="relative">
            <SearchIcon className="h-3.5 w-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-zinc-400" />
            <input
              type="text"
              placeholder="Search findings..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="h-8 pl-8 pr-3 rounded border border-zinc-800 bg-zinc-950 text-xs text-zinc-200 placeholder-zinc-400 focus:outline-none focus:border-zinc-600 font-mono"
            />
          </div>

          <select
            value={filterStatus}
            onChange={(e) => setFilterStatus(e.target.value)}
            className="h-8 rounded border border-zinc-800 bg-zinc-950 px-2 text-xs text-zinc-300 font-mono focus:outline-none focus:border-zinc-600"
          >
            <option value="all">All Statuses</option>
            <option value="verified">Verified Only</option>
            <option value="unverified">Unverified Only</option>
            <option value="contradictory">Contradictions</option>
            <option value="rejected">Rejected Claims</option>
          </select>
        </div>
      </div>

      <div className="divide-y divide-zinc-800/80 max-h-[500px] overflow-y-auto">
        {filtered.length === 0 ? (
          <div className="py-12 text-center text-xs font-mono text-zinc-400">
            No findings match your filter criteria.
          </div>
        ) : (
          filtered.map((f) => (
            <div key={f.finding_id} className="p-4 hover:bg-zinc-900/30 transition font-mono text-xs">
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="font-bold text-zinc-100 text-sm">{f.entity_name}</span>
                  <span className="text-zinc-400">/</span>
                  <span className="rounded bg-zinc-800/80 px-2 py-0.5 text-lime-400 font-medium">
                    {f.field_name}
                  </span>
                  <span className="text-[11px] text-zinc-400">
                    Confidence: {(f.confidence * 100).toFixed(0)}%
                  </span>
                </div>
                <StatusBadge type="verification" value={f.verification_status} size="sm" />
              </div>

              {/* Value claim */}
              <div className="mt-2 text-zinc-200 font-sans text-sm">
                {f.value}
              </div>

              {/* Verbatim quote snippet */}
              <div className="mt-2.5 rounded border border-zinc-800 bg-zinc-950/80 p-3">
                <div className="flex items-center gap-1.5 text-[10px] text-zinc-400 font-semibold uppercase tracking-wider mb-1">
                  <CheckCircleIcon className="h-3 w-3 text-lime-400" />
                  <span>Verbatim Web Evidence (Zero-Paraphrase)</span>
                </div>
                <blockquote className="text-zinc-300 italic font-mono text-xs leading-relaxed">
                  "{f.verbatim_quote}"
                </blockquote>
              </div>

              {f.notes && (
                <p className="mt-2 text-[11px] text-zinc-400 font-sans">
                  <span className="font-mono text-zinc-400">Note: </span>
                  {f.notes}
                </p>
              )}
            </div>
          ))
        )}
      </div>
    </div>
  );
}
