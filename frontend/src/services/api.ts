import { env } from '../config/env';

export class ApiError extends Error {
  readonly status: number;
  readonly statusText: string;
  readonly detail: string;
  readonly url: string;

  constructor(status: number, statusText: string, detail: string, url: string) {
    super(detail || `HTTP ${status} ${statusText} from ${url}`);
    this.name = 'ApiError';
    this.status = status;
    this.statusText = statusText;
    this.detail = detail;
    this.url = url;
  }
}

async function extractErrorDetail(response: Response, url: string): Promise<string> {
  try {
    const data = await response.json();
    if (data && typeof data === 'object') {
      if ('detail' in data && typeof data.detail === 'string') {
        return data.detail;
      }
      if ('message' in data && typeof data.message === 'string') {
        return data.message;
      }
    }
  } catch {
    // Non-JSON response
  }
  return `HTTP ${response.status} ${response.statusText} from ${url}`;
}

export async function apiGet<T>(path: string, signal?: AbortSignal): Promise<T> {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  const url = `${env.apiBaseUrl}${normalizedPath}`;

  const response = await fetch(url, {
    method: 'GET',
    headers: {
      Accept: 'application/json',
    },
    signal,
  });

  if (!response.ok) {
    const detail = await extractErrorDetail(response, url);
    throw new ApiError(response.status, response.statusText, detail, url);
  }

  return (await response.json()) as T;
}

export async function apiPost<T, B = unknown>(
  path: string,
  body?: B,
  signal?: AbortSignal,
): Promise<T> {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  const url = `${env.apiBaseUrl}${normalizedPath}`;

  const response = await fetch(url, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'application/json',
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
    signal,
  });

  if (!response.ok) {
    const detail = await extractErrorDetail(response, url);
    throw new ApiError(response.status, response.statusText, detail, url);
  }

  return (await response.json()) as T;
}

export async function apiDelete<T>(path: string, signal?: AbortSignal): Promise<T> {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  const url = `${env.apiBaseUrl}${normalizedPath}`;

  const response = await fetch(url, {
    method: 'DELETE',
    headers: {
      Accept: 'application/json',
    },
    signal,
  });

  if (!response.ok) {
    const detail = await extractErrorDetail(response, url);
    throw new ApiError(response.status, response.statusText, detail, url);
  }

  return (await response.json()) as T;
}
