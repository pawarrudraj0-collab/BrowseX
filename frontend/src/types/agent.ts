import type { ResearchPlan } from './planner';

export type AgentState =
  | 'IDLE'
  | 'VALIDATING'
  | 'PLANNING'
  | 'POLICY_CHECK'
  | 'EXECUTING'
  | 'OBSERVING'
  | 'VERIFYING'
  | 'RECOVERING'
  | 'WAITING_APPROVAL'
  | 'REPORTING'
  | 'COMPLETED'
  | 'PARTIAL'
  | 'FAILED'
  | 'BLOCKED'
  | 'CANCELLED';

export type TaskStatus = 'active' | 'completed' | 'partial' | 'failed' | 'cancelled' | 'blocked';

export type TaskEventType =
  | 'TASK_CREATED'
  | 'VALIDATION_STARTED'
  | 'PLAN_GENERATED'
  | 'BROWSER_SESSION_CREATED'
  | 'STATE_CHANGED'
  | 'ACTION_PROPOSED'
  | 'ACTION_REJECTED'
  | 'ACTION_STARTED'
  | 'ACTION_COMPLETED'
  | 'ACTION_FAILED'
  | 'RECOVERY_STARTED'
  | 'STEP_COMPLETED'
  | 'REPORT_GENERATED'
  | 'REPORT_GENERATION_FAILED'
  | 'COMPLETION_GATE_EVALUATED'
  | 'TASK_CANCELLED'
  | 'TASK_FAILED'
  | 'TASK_PARTIAL'
  | 'TASK_COMPLETED'
  | 'APPROVAL_REQUESTED'
  | 'APPROVAL_GRANTED'
  | 'APPROVAL_REJECTED'
  | 'APPROVAL_CANCELLED'
  | 'TASK_KILLED'
  | 'KILL_SWITCH_ACTIVATED'
  | 'SECURITY_ALERT'
  | 'PROVIDER_FALLBACK';

export interface ResearchProgress {
  total_steps: number;
  completed_steps: number;
  pending_steps: number;
  failed_steps: number;
  current_step_id?: string | null;
  visited_urls: string[];
  executed_actions: number;
  recovery_count: number;
}

export interface TaskResponse {
  task_id: string;
  objective: string;
  status: TaskStatus;
  current_state: AgentState;
  progress: ResearchProgress;
  created_at: string;
  updated_at: string;
  completed_at?: string | null;
  error_summary?: string | null;
  plan?: ResearchPlan | null;
}

export interface TaskEvent {
  event_id: string;
  task_id: string;
  event_type: TaskEventType;
  timestamp: string;
  data: Record<string, unknown>;
}

export interface TaskEventsResponse {
  task_id: string;
  events: TaskEvent[];
  total: number;
  limit: number;
  offset: number;
}

export interface TaskListResponse {
  tasks: TaskResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface CreateTaskRequest {
  objective: string;
  preferred_source_count?: number;
  comparison_criteria?: string[];
}
