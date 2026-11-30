export type ApprovalStatus =
  | 'pending'
  | 'approved'
  | 'rejected'
  | 'expired'
  | 'cancelled'
  | 'consumed';

export type RiskLevel = 'low' | 'medium' | 'high' | 'critical';

export interface ApprovalRequest {
  approval_id: string;
  task_id: string;
  action_type: string;
  requested_operation: Record<string, unknown>;
  target_domain?: string | null;
  explanation: string;
  risk_level: RiskLevel;
  operation_hash: string;
  created_at: string;
  expires_at: string;
  status: ApprovalStatus;
  decided_at?: string | null;
  decision_reason?: string | null;
}

export interface ApprovalDecisionRequest {
  reason?: string | null;
}

export interface ApprovalResponse {
  approval: ApprovalRequest;
  message: string;
}

export interface ApprovalsListResponse {
  task_id: string;
  total: number;
  approvals: ApprovalRequest[];
}
