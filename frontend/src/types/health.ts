export type RuntimeStatus = 'READY' | 'DEGRADED' | 'UNAVAILABLE' | 'ERROR';

export interface HealthResponse {
  status: 'ok' | 'degraded' | 'error' | string;
  service: string;
  version: string;
  environment: string;
  timestamp: string;
}
