import { apiGet } from './api';
import type {
  FindingsResponse,
  ResearchReportResponse,
  SourcesResponse,
  VerificationSummaryResponse,
} from '../types/research';

export async function getTaskSources(taskId: string, signal?: AbortSignal): Promise<SourcesResponse> {
  return apiGet<SourcesResponse>(`/api/agent/tasks/${encodeURIComponent(taskId)}/sources`, signal);
}

export async function getTaskFindings(taskId: string, signal?: AbortSignal): Promise<FindingsResponse> {
  return apiGet<FindingsResponse>(`/api/agent/tasks/${encodeURIComponent(taskId)}/findings`, signal);
}

export async function getTaskVerification(
  taskId: string,
  signal?: AbortSignal,
): Promise<VerificationSummaryResponse> {
  return apiGet<VerificationSummaryResponse>(
    `/api/agent/tasks/${encodeURIComponent(taskId)}/verification`,
    signal,
  );
}

export async function getTaskReport(
  taskId: string,
  signal?: AbortSignal,
): Promise<ResearchReportResponse> {
  return apiGet<ResearchReportResponse>(`/api/agent/tasks/${encodeURIComponent(taskId)}/report`, signal);
}
