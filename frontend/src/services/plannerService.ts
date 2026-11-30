import { apiGet, apiPost } from './api';
import type {
  PlannerModelsResponse,
  PlannerStatusResponse,
  SetPlannerModelResponse,
} from '../types/planner';

export async function fetchPlannerStatus(signal?: AbortSignal): Promise<PlannerStatusResponse> {
  return apiGet<PlannerStatusResponse>('/api/planner/status', signal);
}

export async function fetchPlannerModels(signal?: AbortSignal): Promise<PlannerModelsResponse> {
  return apiGet<PlannerModelsResponse>('/api/planner/models', signal);
}

export async function setPlannerModel(
  provider: 'groq' | 'gemini',
  model: string,
  signal?: AbortSignal,
): Promise<SetPlannerModelResponse> {
  return apiPost<SetPlannerModelResponse, { provider: 'groq' | 'gemini'; model: string }>(
    '/api/planner/model',
    { provider, model },
    signal,
  );
}

export async function generatePlan(
  payload: { objective: string; preferred_source_count?: number; comparison_criteria?: string[] },
  signal?: AbortSignal,
): Promise<{ plan: unknown; model: string; metadata: unknown }> {
  return apiPost('/api/planner/plan', payload, signal);
}
