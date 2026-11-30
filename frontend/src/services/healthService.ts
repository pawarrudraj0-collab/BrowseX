import { apiGet } from './api';
import type { HealthResponse, RuntimeStatus } from '../types/health';
import type { PlannerStatusResponse } from '../types/planner';

export function fetchHealthStatus(signal?: AbortSignal): Promise<HealthResponse> {
  return apiGet<HealthResponse>('/api/health', signal);
}

export function getBackendStatus(health: HealthResponse | null, isError?: boolean): RuntimeStatus {
  if (isError || health === null) return 'UNAVAILABLE';
  if (health.status === 'ok') return 'READY';
  if (health.status === 'degraded') return 'DEGRADED';
  return 'ERROR';
}

export function getPlannerStatus(planner: PlannerStatusResponse | null, isError?: boolean): RuntimeStatus {
  if (isError || planner === null) return 'UNAVAILABLE';
  if (planner.ready && planner.configured) return 'READY';
  if (planner.configured && !planner.ready) return 'DEGRADED';
  if (!planner.configured) return 'DEGRADED';
  return 'ERROR';
}
