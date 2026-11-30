import { apiGet, apiPost } from './api';
import type {
  CreateTaskRequest,
  TaskEventsResponse,
  TaskListResponse,
  TaskResponse,
} from '../types/agent';

export async function createTask(
  payload: CreateTaskRequest,
  signal?: AbortSignal,
): Promise<TaskResponse> {
  return apiPost<TaskResponse, CreateTaskRequest>('/api/agent/tasks', payload, signal);
}

export async function getTask(taskId: string, signal?: AbortSignal): Promise<TaskResponse> {
  return apiGet<TaskResponse>(`/api/agent/tasks/${encodeURIComponent(taskId)}`, signal);
}

export async function listTasks(
  limit = 20,
  offset = 0,
  signal?: AbortSignal,
): Promise<TaskListResponse> {
  return apiGet<TaskListResponse>(`/api/agent/tasks?limit=${limit}&offset=${offset}`, signal);
}

export async function getTaskEvents(
  taskId: string,
  limit = 100,
  offset = 0,
  signal?: AbortSignal,
): Promise<TaskEventsResponse> {
  return apiGet<TaskEventsResponse>(
    `/api/agent/tasks/${encodeURIComponent(taskId)}/events?limit=${limit}&offset=${offset}`,
    signal,
  );
}

export async function cancelTask(taskId: string, signal?: AbortSignal): Promise<TaskResponse> {
  return apiPost<TaskResponse>(`/api/agent/tasks/${encodeURIComponent(taskId)}/cancel`, undefined, signal);
}

export async function killTask(taskId: string, signal?: AbortSignal): Promise<TaskResponse> {
  return apiPost<TaskResponse>(`/api/agent/tasks/${encodeURIComponent(taskId)}/kill`, undefined, signal);
}

export async function getTaskTrace(taskId: string, signal?: AbortSignal): Promise<Record<string, unknown>> {
  return apiGet<Record<string, unknown>>(`/api/agent/tasks/${encodeURIComponent(taskId)}/trace`, signal);
}
