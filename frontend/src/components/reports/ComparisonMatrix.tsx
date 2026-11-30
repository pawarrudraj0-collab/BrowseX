import { useState } from 'react';
import type { ComparisonMatrixEntry } from '../../types/research';
import { ExternalLinkIcon, CheckCircleIcon, AlertTriangleIcon } from '../common/Icons';

interface ComparisonMatrixProps {
  matrix: ComparisonMatrixEntry[];
}

export function ComparisonMatrix({ matrix }: ComparisonMatrixProps) {
  const [selectedEntity, setSelectedEntity] = useState<string | null>(null);

  if (matrix.length === 0) {
    return (
      <div className="rounded-lg border border-zinc-800 bg-[#0f1318] p-6 text-center text-zinc-400 font-mono text-xs">
        No comparison matrix generated. Either the research objective does not specify comparison criteria or research is inconclusive.
      </div>
    );
  }

  // Collect all distinct criterion keys across all entities
  const allFieldKeys = Array.from(
    new Set(
      matrix.flatMap((row) => [
        ...Object.keys(row.fields),
        ...row.missing_fields,
      ])
    )
  ).sort();

  return (
    <div className="rounded-lg border border-zinc-800 bg-[#0f1318] overflow-hidden">
      <div className="border-b border-zinc-800 px-5 py-4 bg-zinc-900/40 flex items-center justify-between">
        <div>
          <h3 className="text-sm font-semibold font-mono text-zinc-100 uppercase tracking-wider">
            Multi-Entity Comparison Matrix
          </h3>
          <p className="mt-0.5 text-xs text-zinc-400">
            Ground-truth comparison backed strictly by verified verbatim web evidence.
          </p>
        </div>
        <span className="rounded bg-zinc-800 border border-zinc-700 px-2.5 py-1 text-xs font-mono text-lime-400">
          {matrix.length} Entities Evaluated
        </span>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-left font-mono text-xs border-collapse">
          <thead>
            <tr className="border-b border-zinc-800 bg-zinc-950/60 text-zinc-400">
              <th className="py-3 px-4 font-semibold uppercase tracking-wider border-r border-zinc-800/80 sticky left-0 bg-[#0f1318]">
                Entity / Option
              </th>
              {allFieldKeys.map((key) => (
                <th key={key} className="py-3 px-4 font-semibold uppercase tracking-wider border-r border-zinc-800/80 min-w-44">
                  {key}
                </th>
              ))}
              <th className="py-3 px-4 font-semibold uppercase tracking-wider min-w-36">
                Backing Sources
              </th>
            </tr>
          </thead>
          <tbody className="divide-y divide-zinc-800/80">
            {matrix.map((row) => {
              const isSelected = selectedEntity === row.entity_name;
              return (
                <tr
                  key={row.entity_name}
                  className={`hover:bg-zinc-900/40 transition cursor-pointer ${
                    isSelected ? 'bg-zinc-900/70' : ''
                  }`}
                  onClick={() => setSelectedEntity(isSelected ? null : row.entity_name)}
                >
                  {/* Entity Name */}
                  <td className="py-3.5 px-4 font-bold text-zinc-100 border-r border-zinc-800/80 sticky left-0 bg-[#0f1318]">
                    <div className="flex items-center gap-2">
                      <span className="text-lime-400">▸</span>
                      <span>{row.entity_name}</span>
                    </div>
                  </td>

                  {/* Criteria values */}
                  {allFieldKeys.map((key) => {
                    const value = row.fields[key];
                    const quote = row.evidence_quotes[key];
                    const isMissing = row.missing_fields.includes(key);

                    if (isMissing) {
                      return (
                        <td key={key} className="py-3.5 px-4 border-r border-zinc-800/80 text-zinc-400 bg-zinc-950/20">
                          <div className="flex items-center gap-1.5 text-amber-400/80">
                            <AlertTriangleIcon className="h-3 w-3 shrink-0" />
                            <span className="italic">Not Stated</span>
                          </div>
                        </td>
                      );
                    }

                    if (value) {
                      return (
                        <td key={key} className="py-3.5 px-4 border-r border-zinc-800/80 text-zinc-200">
                          <div className="flex items-start gap-1.5">
                            <CheckCircleIcon className="h-3.5 w-3.5 text-lime-400 shrink-0 mt-0.5" />
                            <span className="font-sans font-medium text-xs text-zinc-100">{value}</span>
                          </div>
                          {quote && (
                            <p className="mt-1 text-[10px] text-zinc-400 font-mono italic line-clamp-2" title={quote}>
                              "{quote}"
                            </p>
                          )}
                        </td>
                      );
                    }

                    return (
                      <td key={key} className="py-3.5 px-4 border-r border-zinc-800/80 text-zinc-400">
                        —
                      </td>
                    );
                  })}

                  {/* Sources */}
                  <td className="py-3.5 px-4">
                    <div className="flex flex-col gap-1">
                      {row.sources.map((src, idx) => (
                        <a
                          key={idx}
                          href={src}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 text-[11px] text-zinc-400 hover:text-lime-300 transition truncate max-w-48"
                          onClick={(e) => e.stopPropagation()}
                        >
                          <span className="truncate">{src.replace(/^https?:\/\//, '')}</span>
                          <ExternalLinkIcon className="h-3 w-3 shrink-0" />
                        </a>
                      ))}
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
