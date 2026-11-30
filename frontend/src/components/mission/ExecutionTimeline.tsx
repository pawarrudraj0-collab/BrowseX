import { useState } from 'react';
import type { TaskEvent, TaskEventType } from '../../types/agent';
import {
  CompassIcon,
  ShieldAlertIcon,
  CheckCircleIcon,
  AlertCircleIcon,
  TerminalIcon,
  EyeIcon,
  CameraIcon,
} from '../common/Icons';
import { CodeBlock } from '../common/CodeBlock';

interface ExecutionTimelineProps {
  events: TaskEvent[];
  isLoading?: boolean;
}

type EventFilter = 'all' | 'actions' | 'security' | 'lifecycle';

function getEventIcon(type: TaskEventType) {
  switch (type) {
    case 'ACTION_PROPOSED':
    case 'ACTION_STARTED':
    case 'ACTION_COMPLETED':
      return <CompassIcon className="h-3.5 w-3.5 text-lime-400" />;
    case 'ACTION_FAILED':
    case 'TASK_FAILED':
      return <AlertCircleIcon className="h-3.5 w-3.5 text-rose-400" />;
    case 'SECURITY_ALERT':
    case 'APPROVAL_REQUESTED':
    case 'APPROVAL_REJECTED':
      return <ShieldAlertIcon className="h-3.5 w-3.5 text-amber-400" />;
    case 'TASK_COMPLETED':
    case 'STEP_COMPLETED':
    case 'APPROVAL_GRANTED':
      return <CheckCircleIcon className="h-3.5 w-3.5 text-emerald-400" />;
    case 'STATE_CHANGED':
    case 'TASK_CREATED':
    case 'PLAN_GENERATED':
      return <TerminalIcon className="h-3.5 w-3.5 text-cyan-400" />;
    default:
      return <EyeIcon className="h-3.5 w-3.5 text-zinc-400" />;
  }
}

function matchesFilter(type: TaskEventType, filter: EventFilter): boolean {
  if (filter === 'all') return true;
  if (filter === 'actions') {
    return (
      type === 'ACTION_PROPOSED' ||
      type === 'ACTION_STARTED' ||
      type === 'ACTION_COMPLETED' ||
      type === 'ACTION_FAILED' ||
      type === 'ACTION_REJECTED' ||
      type === 'RECOVERY_STARTED' ||
      type === 'STEP_COMPLETED'
    );
  }
  if (filter === 'security') {
    return (
      type === 'SECURITY_ALERT' ||
      type === 'APPROVAL_REQUESTED' ||
      type === 'APPROVAL_GRANTED' ||
      type === 'APPROVAL_REJECTED' ||
      type === 'APPROVAL_CANCELLED' ||
      type === 'TASK_KILLED' ||
      type === 'KILL_SWITCH_ACTIVATED'
    );
  }
  if (filter === 'lifecycle') {
    return (
      type === 'TASK_CREATED' ||
      type === 'VALIDATION_STARTED' ||
      type === 'PLAN_GENERATED' ||
      type === 'STATE_CHANGED' ||
      type === 'REPORT_GENERATED' ||
      type === 'TASK_COMPLETED' ||
      type === 'TASK_FAILED' ||
      type === 'TASK_CANCELLED'
    );
  }
  return true;
}

export function ExecutionTimeline({ events, isLoading }: ExecutionTimelineProps) {
  const [filter, setFilter] = useState<EventFilter>('all');
  const [expandedEvents, setExpandedEvents] = useState<Record<string, boolean>>({});

  const toggleExpand = (id: string) => {
    setExpandedEvents((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const filteredEvents = events.filter((e) => matchesFilter(e.event_type, filter));

  return (
    <div className="rounded-lg border border-zinc-800 bg-[#0f1318] overflow-hidden flex flex-col h-full">
      {/* Header and Filter Controls */}
      <div className="border-b border-zinc-800 p-4 bg-zinc-900/40 flex items-center justify-between gap-4">
        <div className="flex items-center gap-2">
          <TerminalIcon className="h-4 w-4 text-zinc-400" />
          <h3 className="text-sm font-semibold font-mono text-zinc-200">Execution Timeline</h3>
          <span className="rounded bg-zinc-800 px-2 py-0.5 text-[10px] font-mono text-zinc-400">
            {events.length} events
          </span>
        </div>

        <div className="flex items-center gap-1 rounded bg-zinc-950 p-1 border border-zinc-800 text-xs">
          {(['all', 'actions', 'security', 'lifecycle'] as EventFilter[]).map((f) => (
            <button
              key={f}
              type="button"
              onClick={() => setFilter(f)}
              className={`rounded px-2.5 py-1 font-mono uppercase text-[10px] font-medium transition ${
                filter === f
                  ? 'bg-zinc-800 text-lime-400 shadow-xs'
                  : 'text-zinc-400 hover:text-zinc-200'
              }`}
            >
              {f}
            </button>
          ))}
        </div>
      </div>

      {/* Timeline Stream */}
      <div className="p-4 overflow-y-auto max-h-[580px] space-y-3 font-mono text-xs">
        {filteredEvents.length === 0 ? (
          <div className="py-12 text-center text-zinc-400">
            {isLoading ? 'Loading execution events...' : 'No events match the selected filter.'}
          </div>
        ) : (
          filteredEvents.map((event) => {
            const hasData = Object.keys(event.data).length > 0;
            const isExpanded = !!expandedEvents[event.event_id];
            const timestampFormatted = new Date(event.timestamp).toLocaleTimeString([], {
              hour12: false,
              hour: '2-digit',
              minute: '2-digit',
              second: '2-digit',
            });

            // Extract primary summary string from event.data
            let summary = '';
            if (event.data.reason) summary = String(event.data.reason);
            else if (event.data.url) summary = `Navigated: ${event.data.url}`;
            else if (event.data.target) summary = `Target: ${event.data.target}`;
            else if (event.data.explanation) summary = String(event.data.explanation);
            else if (event.data.error) summary = `Error: ${event.data.error}`;
            else if (event.data.model) summary = `Model: ${event.data.model}`;
            else if (event.data.to_state) summary = `Transition -> ${event.data.to_state}`;

            const screenshotUrl = event.data.screenshot_url as string | undefined;

            return (
              <div
                key={event.event_id}
                className="relative pl-6 pb-2 border-l border-zinc-800 last:border-l-transparent group"
              >
                {/* Node icon */}
                <div className="absolute -left-2.5 top-0 flex h-5 w-5 items-center justify-center rounded-full border border-zinc-700 bg-zinc-900 group-hover:border-zinc-500 transition">
                  {getEventIcon(event.event_type)}
                </div>

                <div className="rounded border border-zinc-800/80 bg-zinc-950/60 p-3 hover:border-zinc-700 transition">
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-[10px] text-zinc-400">{timestampFormatted}</span>
                      <span className="font-bold text-zinc-200">{event.event_type}</span>
                      {Boolean(event.data.tier) && (
                        <span className="rounded bg-zinc-800 px-1 text-[10px] text-zinc-300">
                          {String(event.data.tier)}
                        </span>
                      )}
                    </div>
                    {hasData && (
                      <button
                        type="button"
                        onClick={() => toggleExpand(event.event_id)}
                        className="text-[10px] text-zinc-400 hover:text-zinc-200 transition"
                      >
                        {isExpanded ? '[-] Hide Payload' : '[+] Inspect'}
                      </button>
                    )}
                  </div>

                  {summary && (
                    <p className="mt-1.5 text-zinc-300 leading-relaxed font-sans text-xs">
                      {summary}
                    </p>
                  )}

                  {screenshotUrl && (
                    <div className="mt-2.5 flex items-center gap-2">
                      <CameraIcon className="h-4 w-4 text-lime-400" />
                      <span className="text-zinc-400 text-[11px]">Screenshot captured:</span>
                      <a
                        href={screenshotUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="text-lime-400 hover:underline text-[11px]"
                      >
                        View Full Screenshot ↗
                      </a>
                    </div>
                  )}

                  {isExpanded && hasData && (
                    <div className="mt-3">
                      <CodeBlock
                        content={JSON.stringify(event.data, null, 2)}
                        language="json"
                        title={`Event Payload (${event.event_id})`}
                      />
                    </div>
                  )}
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
