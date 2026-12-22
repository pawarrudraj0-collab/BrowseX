import type { AgentState, TaskStatus } from '../../types/agent';
import type { RiskLevel } from '../../types/approval';
import type { ReportCompletionStatus, VerificationStatus } from '../../types/research';

interface StatusBadgeProps {
  type: 'state' | 'task_status' | 'verification' | 'risk' | 'completion';
  value: string;
  size?: 'sm' | 'md';
}

export function StatusBadge({ type, value, size = 'sm' }: StatusBadgeProps) {
  const sizeClasses = size === 'sm' ? 'px-2 py-0.5 text-xs' : 'px-2.5 py-1 text-xs tracking-wide';

  if (type === 'state') {
    const state = value.toUpperCase() as AgentState;
    switch (state) {
      case 'IDLE':
        return (
          <span className={`inline-flex items-center gap-1.5 rounded font-mono font-medium border border-zinc-800 bg-zinc-900/60 text-zinc-400 ${sizeClasses}`}>
            <span className="h-1.5 w-1.5 rounded-full bg-zinc-500" />
            IDLE
          </span>
        );
      case 'VALIDATING':
      case 'PLANNING':
        return (
          <span className={`inline-flex items-center gap-1.5 rounded font-mono font-medium border border-cyan-500/30 bg-cyan-950/40 text-cyan-300 ${sizeClasses}`}>
            <span className="h-1.5 w-1.5 rounded-full bg-cyan-400 animate-pulse" />
            {state}
          </span>
        );
      case 'POLICY_CHECK':
      case 'EXECUTING':
      case 'OBSERVING':
      case 'VERIFYING':
      case 'REPORTING':
        return (
          <span className={`inline-flex items-center gap-1.5 rounded font-mono font-medium border border-lime-500/40 bg-lime-950/30 text-lime-300 shadow-[0_0_10px_rgba(163,230,53,0.1)] ${sizeClasses}`}>
            <span className="h-1.5 w-1.5 rounded-full bg-lime-400 animate-ping" />
            {state}
          </span>
        );
      case 'WAITING_APPROVAL':
        return (
          <span className={`inline-flex items-center gap-1.5 rounded font-mono font-medium border border-amber-500/50 bg-amber-950/40 text-amber-300 shadow-[0_0_12px_rgba(245,158,11,0.15)] ${sizeClasses}`}>
            <span className="h-1.5 w-1.5 rounded-full bg-amber-400 animate-pulse" />
            WAITING APPROVAL
          </span>
        );
      case 'RECOVERING':
        return (
          <span className={`inline-flex items-center gap-1.5 rounded font-mono font-medium border border-amber-500/40 bg-amber-950/30 text-amber-300 ${sizeClasses}`}>
            <span className="h-1.5 w-1.5 rounded-full bg-amber-400" />
            RECOVERING
          </span>
        );
      case 'COMPLETED':
        return (
          <span className={`inline-flex items-center gap-1.5 rounded font-mono font-medium border border-emerald-500/40 bg-emerald-950/30 text-emerald-300 ${sizeClasses}`}>
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
            COMPLETED
          </span>
        );
      case 'PARTIAL':
        return (
          <span className={`inline-flex items-center gap-1.5 rounded font-mono font-medium border border-amber-500/40 bg-amber-950/30 text-amber-300 ${sizeClasses}`}>
            <span className="h-1.5 w-1.5 rounded-full bg-amber-400" />
            PARTIAL
          </span>
        );
      case 'FAILED':
      case 'BLOCKED':
        return (
          <span className={`inline-flex items-center gap-1.5 rounded font-mono font-medium border border-rose-500/40 bg-rose-950/40 text-rose-300 ${sizeClasses}`}>
            <span className="h-1.5 w-1.5 rounded-full bg-rose-400" />
            {state}
          </span>
        );
      case 'CANCELLED':
        return (
          <span className={`inline-flex items-center gap-1.5 rounded font-mono font-medium border border-zinc-700 bg-zinc-800/50 text-zinc-300 ${sizeClasses}`}>
            <span className="h-1.5 w-1.5 rounded-full bg-zinc-400" />
            CANCELLED
          </span>
        );
      default:
        return (
          <span className={`inline-flex items-center gap-1.5 rounded font-mono font-medium border border-zinc-800 bg-zinc-900 text-zinc-300 ${sizeClasses}`}>
            {value}
          </span>
        );
    }
  }

  if (type === 'task_status') {
    const status = value.toLowerCase() as TaskStatus;
    switch (status) {
      case 'active':
        return (
          <span className={`inline-flex items-center gap-1.5 rounded font-mono font-medium border border-lime-500/40 bg-lime-950/30 text-lime-300 ${sizeClasses}`}>
            <span className="h-1.5 w-1.5 rounded-full bg-lime-400 animate-pulse" />
            ACTIVE
          </span>
        );
      case 'completed':
        return (
          <span className={`inline-flex items-center gap-1.5 rounded font-mono font-medium border border-emerald-500/40 bg-emerald-950/30 text-emerald-300 ${sizeClasses}`}>
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
            COMPLETED
          </span>
        );
      case 'partial':
        return (
          <span className={`inline-flex items-center gap-1.5 rounded font-mono font-medium border border-amber-500/40 bg-amber-950/30 text-amber-300 ${sizeClasses}`}>
            <span className="h-1.5 w-1.5 rounded-full bg-amber-400" />
            PARTIAL
          </span>
        );
      case 'failed':
        return (
          <span className={`inline-flex items-center gap-1.5 rounded font-mono font-medium border border-rose-500/40 bg-rose-950/30 text-rose-300 ${sizeClasses}`}>
            <span className="h-1.5 w-1.5 rounded-full bg-rose-400" />
            FAILED
          </span>
        );
      case 'blocked':
        return (
          <span className={`inline-flex items-center gap-1.5 rounded font-mono font-medium border border-rose-500/40 bg-rose-950/30 text-rose-300 ${sizeClasses}`}>
            <span className="h-1.5 w-1.5 rounded-full bg-rose-400" />
            BLOCKED
          </span>
        );
      case 'cancelled':
        return (
          <span className={`inline-flex items-center gap-1.5 rounded font-mono font-medium border border-zinc-700 bg-zinc-800/40 text-zinc-300 ${sizeClasses}`}>
            <span className="h-1.5 w-1.5 rounded-full bg-zinc-400" />
            CANCELLED
          </span>
        );
    }
  }

  if (type === 'verification') {
    const vStatus = value.toLowerCase() as VerificationStatus;
    switch (vStatus) {
      case 'verified':
        return (
          <span className={`inline-flex items-center gap-1 rounded font-mono font-medium border border-emerald-500/40 bg-emerald-950/40 text-emerald-300 ${sizeClasses}`}>
            ✓ VERIFIED
          </span>
        );
      case 'unverified':
        return (
          <span className={`inline-flex items-center gap-1 rounded font-mono font-medium border border-amber-500/40 bg-amber-950/40 text-amber-300 ${sizeClasses}`}>
            ? UNVERIFIED
          </span>
        );
      case 'contradictory':
        return (
          <span className={`inline-flex items-center gap-1 rounded font-mono font-medium border border-purple-500/40 bg-purple-950/40 text-purple-300 ${sizeClasses}`}>
            ⚠ CONTRADICTION
          </span>
        );
      case 'rejected':
        return (
          <span className={`inline-flex items-center gap-1 rounded font-mono font-medium border border-rose-500/40 bg-rose-950/40 text-rose-300 ${sizeClasses}`}>
            ✕ REJECTED
          </span>
        );
    }
  }

  if (type === 'risk') {
    const risk = value.toLowerCase() as RiskLevel;
    switch (risk) {
      case 'low':
        return (
          <span className={`inline-flex items-center rounded font-mono font-medium border border-zinc-700 bg-zinc-800/60 text-zinc-300 ${sizeClasses}`}>
            LOW RISK
          </span>
        );
      case 'medium':
        return (
          <span className={`inline-flex items-center rounded font-mono font-medium border border-amber-500/40 bg-amber-950/30 text-amber-300 ${sizeClasses}`}>
            MEDIUM RISK
          </span>
        );
      case 'high':
        return (
          <span className={`inline-flex items-center rounded font-mono font-medium border border-orange-500/40 bg-orange-950/40 text-orange-300 ${sizeClasses}`}>
            HIGH RISK
          </span>
        );
      case 'critical':
        return (
          <span className={`inline-flex items-center rounded font-mono font-medium border border-rose-500/50 bg-rose-950/50 text-rose-200 ${sizeClasses}`}>
            CRITICAL
          </span>
        );
    }
  }

  if (type === 'completion') {
    const comp = value.toLowerCase() as ReportCompletionStatus;
    switch (comp) {
      case 'complete':
        return (
          <span className={`inline-flex items-center gap-1.5 rounded font-mono font-medium border border-emerald-500/40 bg-emerald-950/30 text-emerald-300 ${sizeClasses}`}>
            <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
            COMPLETE
          </span>
        );
      case 'partial':
        return (
          <span className={`inline-flex items-center gap-1.5 rounded font-mono font-medium border border-amber-500/40 bg-amber-950/30 text-amber-300 ${sizeClasses}`}>
            <span className="h-1.5 w-1.5 rounded-full bg-amber-400" />
            PARTIAL
          </span>
        );
      case 'inconclusive':
        return (
          <span className={`inline-flex items-center gap-1.5 rounded font-mono font-medium border border-zinc-700 bg-zinc-800/40 text-zinc-300 ${sizeClasses}`}>
            <span className="h-1.5 w-1.5 rounded-full bg-zinc-400" />
            INCONCLUSIVE
          </span>
        );
    }
  }

  return (
    <span className={`inline-flex items-center rounded font-mono font-medium border border-zinc-800 bg-zinc-900 text-zinc-300 ${sizeClasses}`}>
      {value}
    </span>
  );
}
