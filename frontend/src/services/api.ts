import { env } from '../config/env';

const DEFAULT_TIMEOUT_MS = 20000;
const RETRYABLE_STATUSES = new Set([502, 503, 504]);
const MAX_GET_RETRIES = 2;
const SLOW_REQUEST_THRESHOLD_MS = 3500;

type WakeListener = (isWaking: boolean) => void;
const wakeListeners = new Set<WakeListener>();
let activeSlowCount = 0;

function notifyWakeListeners(): void {
  const isWaking = activeSlowCount > 0;
  wakeListeners.forEach((fn) => fn(isWaking));
}

export function subscribeBackendWakeState(listener: WakeListener): () => void {
  wakeListeners.add(listener);
  listener(activeSlowCount > 0);
  return () => {
    wakeListeners.delete(listener);
  };
}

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

function createCombinedSignal(
  externalSignal?: AbortSignal,
  timeoutMs: number = DEFAULT_TIMEOUT_MS,
): { signal: AbortSignal; cleanup: () => void } {
  const timeoutSignal = AbortSignal.timeout(timeoutMs);
  if (!externalSignal) {
    return { signal: timeoutSignal, cleanup: () => {} };
  }
  if (typeof AbortSignal.any === 'function') {
    return { signal: AbortSignal.any([externalSignal, timeoutSignal]), cleanup: () => {} };
  }
  const controller = new AbortController();
  const onAbort = () => controller.abort();
  externalSignal.addEventListener('abort', onAbort, { once: true });
  timeoutSignal.addEventListener('abort', onAbort, { once: true });
  return {
    signal: controller.signal,
    cleanup: () => {
      externalSignal.removeEventListener('abort', onAbort);
      timeoutSignal.removeEventListener('abort', onAbort);
    },
  };
}

function buildAuthHeaders(): Record<string, string> {
  const apiKey = (import.meta.env.VITE_API_KEY as string | undefined)?.trim();
  return apiKey ? { Authorization: `Bearer ${apiKey}` } : {};
}

async function fetchWithResilience<T>(
  path: string,
  init: RequestInit,
  options?: { signal?: AbortSignal; retries?: number; timeoutMs?: number },
): Promise<T> {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  const url = `${env.apiBaseUrl}${normalizedPath}`;
  const maxRetries = options?.retries ?? 0;
  const timeoutMs = options?.timeoutMs ?? DEFAULT_TIMEOUT_MS;

  let slowMarked = false;
  const slowTimer = setTimeout(() => {
    slowMarked = true;
    activeSlowCount += 1;
    notifyWakeListeners();
  }, SLOW_REQUEST_THRESHOLD_MS);

  try {
    let lastError: unknown;
    for (let attempt = 0; attempt <= maxRetries; attempt++) {
      const { signal, cleanup } = createCombinedSignal(options?.signal, timeoutMs);
      try {
        const response = await fetch(url, {
          ...init,
          headers: {
            ...buildAuthHeaders(),
            ...(init.headers as Record<string, string> | undefined),
          },
          signal,
        });

        if (!response.ok) {
          const detail = await extractErrorDetail(response, url);
          if (RETRYABLE_STATUSES.has(response.status) && attempt < maxRetries) {
            if (!slowMarked) {
              slowMarked = true;
              activeSlowCount += 1;
              notifyWakeListeners();
            }
            await new Promise((r) => setTimeout(r, 400 * (attempt + 1)));
            continue;
          }
          throw new ApiError(response.status, response.statusText, detail, url);
        }

        return (await response.json()) as T;
      } catch (err) {
        lastError = err;
        const isCallerAbort = options?.signal?.aborted === true;
        if (isCallerAbort || err instanceof ApiError) {
          throw err;
        }
        if (attempt < maxRetries) {
          if (!slowMarked) {
            slowMarked = true;
            activeSlowCount += 1;
            notifyWakeListeners();
          }
          await new Promise((r) => setTimeout(r, 400 * (attempt + 1)));
          continue;
        }
        throw err;
      } finally {
        cleanup();
      }
    }
    throw lastError instanceof Error ? lastError : new Error(`Request failed: ${url}`);
  } finally {
    clearTimeout(slowTimer);
    if (slowMarked) {
      activeSlowCount = Math.max(0, activeSlowCount - 1);
      notifyWakeListeners();
    }
  }
}

export async function apiGet<T>(path: string, signal?: AbortSignal): Promise<T> {
  return fetchWithResilience<T>(
    path,
    {
      method: 'GET',
      headers: { Accept: 'application/json' },
    },
    { signal, retries: MAX_GET_RETRIES },
  );
}

export async function apiPost<T, B = unknown>(
  path: string,
  body?: B,
  signal?: AbortSignal,
): Promise<T> {
  return fetchWithResilience<T>(
    path,
    {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'application/json',
      },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    },
    { signal, retries: 0 },
  );
}

export async function apiDelete<T>(path: string, signal?: AbortSignal): Promise<T> {
  return fetchWithResilience<T>(
    path,
    {
      method: 'DELETE',
      headers: { Accept: 'application/json' },
    },
    { signal, retries: 0 },
  );
}
