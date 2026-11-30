import type { SourceRecord } from '../../types/research';
import { ExternalLinkIcon, ShieldCheckIcon } from '../common/Icons';

interface SourcesTableProps {
  sources: SourceRecord[];
}

export function SourcesTable({ sources }: SourcesTableProps) {
  if (sources.length === 0) {
    return (
      <div className="rounded-lg border border-zinc-800 bg-[#0f1318] p-6 text-center text-zinc-400 font-mono text-xs">
        No canonical sources recorded for this task.
      </div>
    );
  }

  return (
    <div className="rounded-lg border border-zinc-800 bg-[#0f1318] overflow-hidden">
      <div className="border-b border-zinc-800 px-5 py-4 bg-zinc-900/40 flex items-center justify-between">
        <div>
          <h3 className="text-sm font-semibold font-mono text-zinc-100 uppercase tracking-wider">
            Canonical Cited Web Sources ({sources.length})
          </h3>
          <p className="mt-0.5 text-xs text-zinc-400">
            Validated HTTP/HTTPS web endpoints inspected and verified during research.
          </p>
        </div>
        <div className="flex items-center gap-1.5 text-xs font-mono text-zinc-400">
          <ShieldCheckIcon className="h-4 w-4 text-lime-400" />
          <span>SSRF & Domain Policy Compliant</span>
        </div>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-left font-mono text-xs border-collapse">
          <thead>
            <tr className="border-b border-zinc-800 bg-zinc-950/60 text-zinc-400 uppercase text-[10px] tracking-wider">
              <th className="py-3 px-4">Source URL</th>
              <th className="py-3 px-4">Page Title</th>
              <th className="py-3 px-4">Visits</th>
              <th className="py-3 px-4">Reliability</th>
              <th className="py-3 px-4">HTTP Status</th>
              <th className="py-3 px-4">First Visited</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-800/80">
            {sources.map((s) => (
              <tr key={s.source_id} className="hover:bg-zinc-900/30 transition">
                <td className="py-3.5 px-4 font-medium text-zinc-200 max-w-xs">
                  <a
                    href={s.canonical_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1.5 text-lime-400 hover:text-lime-300 transition truncate max-w-full"
                    title={s.canonical_url}
                  >
                    <span className="truncate">{s.canonical_url}</span>
                    <ExternalLinkIcon className="h-3.5 w-3.5 shrink-0" />
                  </a>
                </td>
                <td className="py-3.5 px-4 text-zinc-300 max-w-xs truncate" title={s.title || ''}>
                  {s.title || '—'}
                </td>
                <td className="py-3.5 px-4 text-zinc-300">
                  {s.visit_count}x
                </td>
                <td className="py-3.5 px-4">
                  <span className="rounded bg-zinc-800 px-2 py-0.5 text-[11px] font-mono text-lime-300">
                    {(s.reliability_score * 100).toFixed(0)}%
                  </span>
                </td>
                <td className="py-3.5 px-4 text-zinc-400">
                  {s.http_status || '200'}
                </td>
                <td className="py-3.5 px-4 text-[11px] text-zinc-400">
                  {new Date(s.first_visited_at).toLocaleTimeString()}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
