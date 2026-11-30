import { useState } from 'react';
import { env } from '../../config/env';
import type { ResearchFinding } from '../../types/research';
import { ExternalLinkIcon, EyeIcon, CameraIcon, CheckCircleIcon } from '../common/Icons';
import { StatusBadge } from '../common/StatusBadge';
import { Modal } from '../common/Modal';

interface ObservationViewerProps {
  currentUrl?: string | null;
  currentTitle?: string | null;
  latestScreenshotUrl?: string | null;
  findings: ResearchFinding[];
  isTerminal?: boolean;
  onViewReport?: () => void;
}

export function ObservationViewer({
  currentUrl,
  currentTitle,
  latestScreenshotUrl,
  findings,
  isTerminal,
  onViewReport,
}: ObservationViewerProps) {
  const [zoomModalOpen, setZoomModalOpen] = useState(false);

  const resolvedScreenshotUrl = latestScreenshotUrl
    ? latestScreenshotUrl.startsWith('/')
      ? `${env.apiBaseUrl}${latestScreenshotUrl}`
      : latestScreenshotUrl
    : null;

  return (
    <div className="space-y-4 flex flex-col h-full">
      {/* Active Webpage Target Card */}
      <div className="rounded-lg border border-zinc-800 bg-[#0f1318] p-4">
        <div className="flex items-center justify-between gap-2 border-b border-zinc-800 pb-3">
          <div className="flex items-center gap-2">
            <EyeIcon className="h-4 w-4 text-lime-400" />
            <span className="text-xs font-mono font-semibold uppercase tracking-wider text-zinc-200">
              Live Browser Viewport
            </span>
          </div>
          {currentUrl && currentUrl !== 'about:blank' && (
            <a
              href={currentUrl}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 rounded bg-zinc-900 border border-zinc-700 px-2 py-0.5 text-[11px] font-mono text-zinc-300 hover:text-white hover:border-zinc-500 transition"
            >
              <span>Visit Target</span>
              <ExternalLinkIcon className="h-3 w-3" />
            </a>
          )}
        </div>

        <div className="mt-3 space-y-1.5 font-mono text-xs">
          <div className="flex items-start gap-2">
            <span className="text-zinc-400 w-12 shrink-0">URL:</span>
            <span className="text-zinc-200 break-all select-all">
              {currentUrl || 'about:blank (Awaiting navigation)'}
            </span>
          </div>
          {currentTitle && (
            <div className="flex items-start gap-2">
              <span className="text-zinc-400 w-12 shrink-0">Title:</span>
              <span className="text-zinc-300 truncate">{currentTitle}</span>
            </div>
          )}
        </div>

        {/* Screenshot Viewport Thumbnail */}
        {resolvedScreenshotUrl ? (
          <div className="mt-4">
            <div className="relative group rounded border border-zinc-800 overflow-hidden bg-zinc-950">
              <img
                src={resolvedScreenshotUrl}
                alt="Active browser viewport"
                className="w-full h-44 object-cover object-top opacity-90 group-hover:opacity-100 transition"
              />
              <button
                type="button"
                onClick={() => setZoomModalOpen(true)}
                className="absolute inset-0 flex items-center justify-center bg-black/50 opacity-0 group-hover:opacity-100 transition text-xs font-mono text-white gap-2 font-medium"
              >
                <CameraIcon className="h-4 w-4 text-lime-400" />
                <span>Zoom Viewport Screenshot</span>
              </button>
            </div>
          </div>
        ) : (
          <div className="mt-4 flex h-36 flex-col items-center justify-center rounded border border-dashed border-zinc-800 bg-zinc-950/40 text-center text-zinc-400 font-mono text-xs p-4">
            <CameraIcon className="h-5 w-5 mb-2 text-zinc-400" />
            <span>Real Chromium automation active.</span>
            <span className="text-[10px] text-zinc-400 mt-0.5">
              Screenshots appear automatically when captured by agent.
            </span>
          </div>
        )}
      </div>

      {/* Extracted Findings Live Stream */}
      <div className="rounded-lg border border-zinc-800 bg-[#0f1318] p-4 flex-1 flex flex-col min-h-[220px]">
        <div className="flex items-center justify-between border-b border-zinc-800 pb-3">
          <div className="flex items-center gap-2">
            <CheckCircleIcon className="h-4 w-4 text-lime-400" />
            <h4 className="text-xs font-mono font-semibold uppercase tracking-wider text-zinc-200">
              Discovered Findings ({findings.length})
            </h4>
          </div>
          {isTerminal && onViewReport && (
            <button
              type="button"
              onClick={onViewReport}
              className="text-xs font-mono text-lime-400 hover:underline"
            >
              Open Full Report →
            </button>
          )}
        </div>

        <div className="mt-3 space-y-2.5 overflow-y-auto max-h-[260px] pr-1">
          {findings.length === 0 ? (
            <div className="py-8 text-center text-xs font-mono text-zinc-400">
              No evidence extracted yet. Findings will stream here in real time.
            </div>
          ) : (
            findings.map((f) => (
              <div
                key={f.finding_id}
                className="rounded border border-zinc-800/80 bg-zinc-950/50 p-2.5 text-xs font-mono"
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <span className="font-bold text-zinc-200">{f.entity_name}</span>
                    <span className="mx-1.5 text-zinc-400">/</span>
                    <span className="text-lime-400">{f.field_name}</span>
                  </div>
                  <StatusBadge type="verification" value={f.verification_status} size="sm" />
                </div>
                <div className="mt-1 text-zinc-300 font-sans">{f.value}</div>
                <blockquote className="mt-1.5 border-l-2 border-lime-500/40 pl-2 text-[11px] text-zinc-400 italic">
                  "{f.verbatim_quote}"
                </blockquote>
              </div>
            ))
          )}
        </div>
      </div>

      {/* Full-size Screenshot Zoom Modal */}
      {resolvedScreenshotUrl && (
        <Modal
          isOpen={zoomModalOpen}
          onClose={() => setZoomModalOpen(false)}
          title="Full Browser Viewport Capture"
          subtitle={currentUrl || undefined}
          maxWidth="max-w-4xl"
        >
          <div className="overflow-auto max-h-[75vh] rounded bg-zinc-950 border border-zinc-800">
            <img
              src={resolvedScreenshotUrl}
              alt="Zoomed browser viewport"
              className="w-full h-auto"
            />
          </div>
        </Modal>
      )}
    </div>
  );
}
