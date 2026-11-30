import { apiGet, apiPost } from './api';
import type {
  ApprovalDecisionRequest,
  ApprovalResponse,
  ApprovalsListResponse,
} from '../types/approval';

export async function listTaskApprovals(
  taskId: string,
  signal?: AbortSignal,
): Promise<ApprovalsListResponse> {
  return apiGet<ApprovalsListResponse>(
    `/api/agent/tasks/${encodeURIComponent(taskId)}/approvals`,
    signal,
  );
}

export async function listAllApprovals(
  status?: string,
  limit = 50,
  signal?: AbortSignal,
): Promise<ApprovalsListResponse> {
  const query = status ? `?status=${encodeURIComponent(status)}&limit=${limit}` : `?limit=${limit}`;
  return apiGet<ApprovalsListResponse>(`/api/agent/approvals${query}`, signal);
}

export async function approveAction(
  taskId: string,
  approvalId: string,
  reason?: string,
  signal?: AbortSignal,
): Promise<ApprovalResponse> {
  const payload: ApprovalDecisionRequest = { reason };
  return apiPost<ApprovalResponse, ApprovalDecisionRequest>(
    `/api/agent/tasks/${encodeURIComponent(taskId)}/approvals/${encodeURIComponent(approvalId)}/approve`,
    payload,
    signal,
  );
}

export async function rejectAction(
  taskId: string,
  approvalId: string,
  reason?: string,
  signal?: AbortSignal,
): Promise<ApprovalResponse> {
  const payload: ApprovalDecisionRequest = { reason };
  return apiPost<ApprovalResponse, ApprovalDecisionRequest>(
    `/api/agent/tasks/${encodeURIComponent(taskId)}/approvals/${encodeURIComponent(approvalId)}/reject`,
    payload,
    signal,
  );
}

export async function cancelApproval(
  taskId: string,
  approvalId: string,
  reason?: string,
  signal?: AbortSignal,
): Promise<ApprovalResponse> {
  const payload: ApprovalDecisionRequest = { reason };
  return apiPost<ApprovalResponse, ApprovalDecisionRequest>(
    `/api/agent/tasks/${encodeURIComponent(taskId)}/approvals/${encodeURIComponent(approvalId)}/cancel`,
    payload,
    signal,
  );
}
