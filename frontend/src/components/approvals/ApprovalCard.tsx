import { useState } from 'react';
import type { ApprovalRequest } from '../../types/approval';
import { StatusBadge } from '../common/StatusBadge';
import { ShieldAlertIcon } from '../common/Icons';
import { Modal } from '../common/Modal';

interface ApprovalCardProps {
  approval: ApprovalRequest;
  onApprove: (taskId: string, approvalId: string, reason?: string) => Promise<void>;
  onReject: (taskId: string, approvalId: string, reason?: string) => Promise<void>;
  onCancel: (taskId: string, approvalId: string, reason?: string) => Promise<void>;
}

export function ApprovalCard({ approval, onApprove, onReject, onCancel }: ApprovalCardProps) {
  const [modalAction, setModalAction] = useState<'approve' | 'reject' | 'cancel' | null>(null);
  const [reasonInput, setReasonInput] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const isPending = approval.status === 'pending';
  const expiresDate = new Date(approval.expires_at);
  const isExpired = Date.now() > expiresDate.getTime();

  const handleConfirmDecision = async () => {
    if (!modalAction) return;
    setIsSubmitting(true);
    setActionError(null);
    try {
      if (modalAction === 'approve') {
        await onApprove(approval.task_id, approval.approval_id, reasonInput.trim() || undefined);
      } else if (modalAction === 'reject') {
        await onReject(approval.task_id, approval.approval_id, reasonInput.trim() || undefined);
      } else if (modalAction === 'cancel') {
        await onCancel(approval.task_id, approval.approval_id, reasonInput.trim() || undefined);
      }
      setModalAction(null);
      setReasonInput('');
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Action failed');
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className={`rounded-lg border bg-[#0f1318] p-5 transition ${
      isPending ? 'border-amber-500/40 shadow-[0_0_15px_rgba(245,158,11,0.05)]' : 'border-zinc-800'
    }`}>
      {/* Header */}
      <div className="flex items-start justify-between gap-4 border-b border-zinc-800/80 pb-3">
        <div className="flex items-center gap-2 flex-wrap">
          <div className="flex items-center gap-1.5 rounded bg-zinc-900 border border-zinc-700 px-2 py-0.5 font-mono text-xs font-bold text-zinc-100">
            <ShieldAlertIcon className="h-3.5 w-3.5 text-amber-400" />
            <span>{approval.action_type}</span>
          </div>
          <span className="font-mono text-xs text-zinc-400">ID: {approval.approval_id}</span>
          <span className="text-zinc-600">·</span>
          <span className="font-mono text-xs text-zinc-400">Task: {approval.task_id}</span>
        </div>

        <div className="flex items-center gap-2">
          <StatusBadge type="risk" value={approval.risk_level} size="sm" />
          <span className={`inline-flex items-center rounded px-2 py-0.5 text-xs font-mono font-medium ${
            approval.status === 'pending'
              ? 'bg-amber-950/60 border border-amber-500/40 text-amber-300'
              : approval.status === 'approved' || approval.status === 'consumed'
              ? 'bg-emerald-950/60 border border-emerald-500/40 text-emerald-300'
              : 'bg-zinc-800 border border-zinc-700 text-zinc-400'
          }`}>
            {approval.status.toUpperCase()}
          </span>
        </div>
      </div>

      {/* Body details */}
      <div className="mt-4 space-y-3 font-mono text-xs">
        <div>
          <span className="text-zinc-400">Target: </span>
          <span className="text-zinc-100 font-bold break-all">
            {approval.target_domain || approval.requested_operation.target as string || 'General Browser'}
          </span>
        </div>

        <div className="rounded border border-zinc-800 bg-zinc-950/60 p-3">
          <p className="text-[11px] text-zinc-400 font-semibold uppercase tracking-wider mb-1">
            Permission Engine Justification:
          </p>
          <p className="font-sans text-xs text-zinc-200 leading-relaxed">
            {approval.explanation}
          </p>
        </div>

        {/* Redacted parameters preview */}
        <div className="rounded border border-zinc-800/80 bg-zinc-950/40 p-2.5">
          <span className="text-[10px] text-zinc-400 uppercase tracking-wider block mb-1">
            Redacted Operation Parameters:
          </span>
          <pre className="text-[11px] text-zinc-300 overflow-x-auto">
            {JSON.stringify(approval.requested_operation, null, 2)}
          </pre>
        </div>

        {/* Cryptographic SHA-256 Hash */}
        <div className="flex items-center justify-between text-[11px] text-zinc-400 border-t border-zinc-800/60 pt-2">
          <span className="truncate">Hash: {approval.operation_hash}</span>
          <span>Expires: {expiresDate.toLocaleTimeString()}</span>
        </div>

        {approval.decision_reason && (
          <div className="text-[11px] text-zinc-400 italic">
            Decision Note: "{approval.decision_reason}"
          </div>
        )}
      </div>

      {/* Decision Controls */}
      {isPending && !isExpired && (
        <div className="mt-5 flex items-center justify-end gap-2 border-t border-zinc-800 pt-3">
          <button
            type="button"
            onClick={() => {
              setModalAction('cancel');
              setReasonInput('');
            }}
            className="rounded border border-zinc-700 bg-zinc-800/60 px-3 py-1.5 text-xs font-mono text-zinc-300 hover:bg-zinc-800 hover:text-white transition"
          >
            Cancel Request
          </button>
          <button
            type="button"
            onClick={() => {
              setModalAction('reject');
              setReasonInput('');
            }}
            className="rounded border border-rose-500/40 bg-rose-950/30 px-3.5 py-1.5 text-xs font-mono font-medium text-rose-300 hover:bg-rose-900/40 transition"
          >
            Reject Action
          </button>
          <button
            type="button"
            onClick={() => {
              setModalAction('approve');
              setReasonInput('');
            }}
            className="rounded border border-lime-500/50 bg-lime-500/10 px-4 py-1.5 text-xs font-mono font-bold text-lime-300 hover:bg-lime-500/20 shadow-[0_0_12px_rgba(163,230,53,0.15)] transition"
          >
            Approve Action →
          </button>
        </div>
      )}

      {/* Decision Confirmation Modal */}
      {modalAction && (
        <Modal
          isOpen={true}
          onClose={() => setModalAction(null)}
          title={`Confirm Security Action: ${modalAction.toUpperCase()}`}
          subtitle={`Approval ID: ${approval.approval_id}`}
        >
          <div className="space-y-4 text-xs font-mono">
            <p className="text-zinc-300 font-sans">
              {modalAction === 'approve'
                ? 'Authorizing this action permits the autonomous browser to execute the specified operation once. The approval token will be consumed immediately upon execution.'
                : modalAction === 'reject'
                ? 'Rejecting this action blocks this specific browser operation. The agent recovery manager will be triggered to evaluate alternative paths.'
                : 'Cancelling this request revokes the pending approval.'}
            </p>

            <div>
              <label className="block text-[11px] text-zinc-400 uppercase tracking-wider mb-1">
                Optional Decision Reason:
              </label>
              <input
                type="text"
                placeholder="e.g. Verified by operator"
                value={reasonInput}
                onChange={(e) => setReasonInput(e.target.value)}
                className="w-full h-8 px-3 rounded border border-zinc-700 bg-zinc-950 text-xs text-zinc-200 placeholder-zinc-400 focus:outline-none focus:border-lime-500 font-mono"
              />
            </div>

            {actionError && (
              <div className="rounded border border-rose-500/30 bg-rose-950/30 p-2 text-rose-300 font-mono text-[11px]">
                {actionError}
              </div>
            )}

            <div className="flex items-center justify-end gap-2 pt-2 border-t border-zinc-800">
              <button
                type="button"
                onClick={() => setModalAction(null)}
                className="rounded border border-zinc-700 bg-zinc-800 px-3 py-1.5 text-zinc-300 hover:text-white"
                disabled={isSubmitting}
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleConfirmDecision}
                disabled={isSubmitting}
                className={`rounded px-4 py-1.5 font-bold transition ${
                  modalAction === 'approve'
                    ? 'bg-lime-500 text-zinc-950 hover:bg-lime-400'
                    : 'bg-rose-600 text-white hover:bg-rose-500'
                }`}
              >
                {isSubmitting ? 'Submitting...' : `Confirm ${modalAction.toUpperCase()}`}
              </button>
            </div>
          </div>
        </Modal>
      )}
    </div>
  );
}
