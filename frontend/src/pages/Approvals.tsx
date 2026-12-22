import { useState, useEffect, useCallback } from 'react';
import type { ApprovalRequest } from '../types/approval';
import { listAllApprovals, approveAction, rejectAction, cancelApproval } from '../services/approvalService';
import { ApprovalCard } from '../components/approvals/ApprovalCard';
import { RefreshIcon, ShieldCheckIcon } from '../components/common/Icons';

export function Approvals() {
  const [approvals, setApprovals] = useState<ApprovalRequest[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<'pending' | 'all' | 'approved' | 'rejected' | 'expired' | 'consumed' | 'cancelled'>('pending');

  const fetchApprovals = useCallback(async (signal?: AbortSignal) => {
    setIsLoading(true);
    setError(null);
    try {
      const res = await listAllApprovals(statusFilter === 'all' ? undefined : statusFilter, 50, signal);
      setApprovals(res.approvals);
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') return;
      setError(err instanceof Error ? err.message : 'Failed to fetch approval requests');
    } finally {
      setIsLoading(false);
    }
  }, [statusFilter]);

  useEffect(() => {
    const controller = new AbortController();
    void fetchApprovals(controller.signal);

    const interval = setInterval(() => {
      if (document.hidden) return;
      void fetchApprovals();
    }, 4000);

    return () => {
      controller.abort();
      clearInterval(interval);
    };
  }, [fetchApprovals]);

  const handleApprove = async (taskId: string, approvalId: string, reason?: string) => {
    await approveAction(taskId, approvalId, reason);
    void fetchApprovals();
  };

  const handleReject = async (taskId: string, approvalId: string, reason?: string) => {
    await rejectAction(taskId, approvalId, reason);
    void fetchApprovals();
  };

  const handleCancel = async (taskId: string, approvalId: string, reason?: string) => {
    await cancelApproval(taskId, approvalId, reason);
    void fetchApprovals();
  };

  const pendingCount = approvals.filter((a) => a.status === 'pending').length;

  return (
    <div className="space-y-6 animate-in fade-in duration-200">
      {/* Header */}
      <div className="border-b border-zinc-800 pb-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 font-mono text-xs text-lime-400 uppercase tracking-widest font-semibold">
            <span>Security Governance & Human-In-The-Loop</span>
          </div>
          <h1 className="mt-1 text-2xl font-bold font-sans text-zinc-100">
            Security Approvals
          </h1>
          <p className="mt-1 text-xs text-zinc-400 font-sans">
            Inspect, authorize, or reject sensitive browser operations requiring operator approval.
          </p>
        </div>

        <button
          type="button"
          onClick={() => void fetchApprovals()}
          disabled={isLoading}
          className="inline-flex items-center gap-1.5 rounded border border-zinc-700 bg-zinc-800 px-3 py-1.5 text-xs font-mono text-zinc-300 hover:text-white transition self-start sm:self-auto"
        >
          <RefreshIcon className={`h-3.5 w-3.5 ${isLoading ? 'animate-spin' : ''}`} />
          <span>Refresh Approvals</span>
        </button>
      </div>

      {/* Security Architecture Notice */}
      <div className="rounded-lg border border-lime-500/20 bg-lime-950/20 p-4 text-xs font-mono">
        <div className="flex items-start gap-3">
          <ShieldCheckIcon className="h-4 w-4 text-lime-400 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <span className="font-bold text-lime-300 uppercase">
              Immutable Policy Boundary Note
            </span>
            <p className="font-sans text-zinc-300 leading-relaxed">
              Financial purchases, payment credentials, password inputs (<code className="text-rose-300 font-mono">type="password"</code>), credential disclosures, arbitrary JavaScript execution (<code className="text-rose-300 font-mono">javascript:</code> URLs, eval), arbitrary file downloads, local filesystem writes, and account destruction are <strong>strictly BLOCKED</strong> by the backend PermissionEngine and can <strong>never</strong> be authorized through this interface. Cross-origin navigation across public research destinations is autonomously <strong>ALLOWED</strong>. Human approvals are strictly limited to sensitive interactions such as clicking authentication navigation buttons, file upload elements, and form submissions.
            </p>
          </div>
        </div>
      </div>

      {/* Filter Tabs */}
      <div className="flex flex-wrap items-center gap-2 border-b border-zinc-800 pb-2 text-xs font-mono">
        {(['pending', 'all', 'approved', 'rejected', 'expired', 'consumed', 'cancelled'] as const).map((s) => (
          <button
            key={s}
            type="button"
            onClick={() => setStatusFilter(s)}
            className={`rounded px-3 py-1.5 uppercase font-medium transition ${
              statusFilter === s
                ? 'bg-zinc-800 text-lime-400 border border-zinc-700'
                : 'text-zinc-400 hover:text-zinc-200'
            }`}
          >
            {s} {s === 'pending' && pendingCount > 0 ? `(${pendingCount})` : ''}
          </button>
        ))}
      </div>

      {error && (
        <div className="rounded border border-rose-500/40 bg-rose-950/30 p-3 text-xs font-mono text-rose-300">
          {error}
        </div>
      )}

      {/* Approvals List */}
      <div className="space-y-4">
        {approvals.length === 0 ? (
          <div className="rounded-lg border border-zinc-800 bg-[#0f1318] p-12 text-center text-zinc-400 font-mono text-xs">
            {isLoading ? (
              'Querying security approvals database...'
            ) : statusFilter === 'pending' ? (
              <div className="space-y-1">
                <p className="text-zinc-300 font-bold">No Pending Approvals</p>
                <p className="text-zinc-400 text-[11px]">
                  All active tasks are running normally within allowed autonomous boundaries.
                </p>
              </div>
            ) : (
              'No approval records found for this filter.'
            )}
          </div>
        ) : (
          approvals.map((approval) => (
            <ApprovalCard
              key={approval.approval_id}
              approval={approval}
              onApprove={handleApprove}
              onReject={handleReject}
              onCancel={handleCancel}
            />
          ))
        )}
      </div>
    </div>
  );
}
