import { getApiBaseUrl } from '@/config/env';
import type { ApiClientOptions, ApiErrorPayload, BodyRequestOptions, QueryValue, RequestOptions, PlatformContext, WorkoutPreferences, WorkoutHistorySummary, ExerciseMedia, NutritionEntry, ReportsOverview } from './types';

export class ApiClientError extends Error {
  readonly status: number;
  readonly payload?: ApiErrorPayload | string;

  constructor(message: string, status: number, payload?: ApiErrorPayload | string) {
    super(message);
    this.name = 'ApiClientError';
    this.status = status;
    this.payload = payload;
  }
}

export class ApiClient {
  private readonly baseUrl: string;
  private readonly token?: ApiClientOptions['token'];
  private readonly defaultHeaders?: HeadersInit;

  constructor(options: ApiClientOptions = {}) {
    this.baseUrl = stripTrailingSlash(options.baseUrl || getApiBaseUrl(typeof window === 'undefined'));
    this.token = options.token;
    this.defaultHeaders = options.defaultHeaders;
  }

  get<T>(path: string, options: RequestOptions = {}): Promise<T> {
    return this.request<T>('GET', path, options);
  }

  post<T, B = unknown>(path: string, options: BodyRequestOptions<B> = {}): Promise<T> {
    return this.request<T>('POST', path, options);
  }

  put<T, B = unknown>(path: string, options: BodyRequestOptions<B> = {}): Promise<T> {
    return this.request<T>('PUT', path, options);
  }

  patch<T, B = unknown>(path: string, options: BodyRequestOptions<B> = {}): Promise<T> {
    return this.request<T>('PATCH', path, options);
  }

  delete<T>(path: string, options: RequestOptions = {}): Promise<T> {
    return this.request<T>('DELETE', path, options);
  }

  getPlatformContext(): Promise<PlatformContext> {
    return this.get<PlatformContext>('/api/platform/context');
  }

  getWorkoutPreferences(): Promise<WorkoutPreferences | null> {
    return this.get<WorkoutPreferences>('/api/workouts/preferences');
  }

  getWorkoutHistory(): Promise<WorkoutHistorySummary> {
    return this.get<WorkoutHistorySummary>('/api/workouts/history');
  }

  getExerciseMedia(): Promise<ExerciseMedia[]> {
    return this.get<ExerciseMedia[]>('/api/workouts/exercise-media');
  }

  getNutritionEntries(limit = 10): Promise<NutritionEntry[]> {
    return this.get<NutritionEntry[]>('/api/nutrition/entries', { query: { limit } });
  }

  getReportsOverview(days = 7): Promise<ReportsOverview> {
    return this.get<ReportsOverview>('/api/reports/overview', { query: { days } });
  }

  private async request<T>(
    method: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE',
    path: string,
    options: RequestOptions | BodyRequestOptions<unknown>
  ): Promise<T> {
    const url = this.buildUrl(path, options.query);
    const token = this.resolveToken();

    const headers = new Headers(this.defaultHeaders);
    if (options.headers) {
      new Headers(options.headers).forEach((value, key) => headers.set(key, value));
    }
    if (token) {
      headers.set('Authorization', `Bearer ${token}`);
    } else {
      const devUserId = getDevUserId();
      if (devUserId) {
        headers.set('x-test-user-id', devUserId);
      }
      const devRole = getDevUserRole();
      if (devRole) {
        headers.set('x-test-user-role', devRole);
      }
    }

    const hasBody = 'body' in options && options.body !== undefined;
    if (hasBody && !headers.has('Content-Type')) {
      headers.set('Content-Type', 'application/json');
    }

    const defaultTimeoutMs = 15000;
    const signal = options.signal || (typeof AbortSignal !== 'undefined' && 'timeout' in AbortSignal ? AbortSignal.timeout(defaultTimeoutMs) : undefined);

    let response: Response;
    try {
      response = await fetch(url, {
        signal,
        ...options,
        method,
        headers,
        body: hasBody ? JSON.stringify(options.body) : undefined
      });
    } catch (err: unknown) {
      if (err instanceof Error && (err.name === 'TimeoutError' || err.name === 'AbortError' || err.message?.includes('timed out'))) {
        throw new ApiClientError(`Request to ${path} timed out after ${defaultTimeoutMs}ms.`, 408, { code: 'REQUEST_TIMEOUT' });
      }
      throw err;
    }

    if (!response.ok) {
      throw await this.buildApiError(response);
    }

    if (response.status === 204) {
      return undefined as T;
    }

    const contentType = response.headers.get('content-type') || '';
    if (!contentType.includes('application/json')) {
      return (await response.text()) as T;
    }

    return (await response.json()) as T;
  }

  private resolveToken(): string | undefined {
    if (typeof this.token === 'function') {
      return normalizeToken(this.token());
    }

    return normalizeToken(this.token);
  }

  private buildUrl(path: string, query?: Record<string, QueryValue>): string {
    const normalizedPath = path.startsWith('/') ? path : `/${path}`;
    const url = new URL(`${this.baseUrl}${normalizedPath}`);

    if (query) {
      Object.entries(query).forEach(([key, value]) => {
        if (value !== undefined && value !== null) {
          url.searchParams.set(key, String(value));
        }
      });
    }

    return url.toString();
  }

  private async buildApiError(response: Response): Promise<ApiClientError> {
    const contentType = response.headers.get('content-type') || '';

    if (contentType.includes('application/json')) {
      const payload = (await response.json()) as ApiErrorPayload;
      const message = payload.error || payload.message || payload.detail || `Request failed with status ${response.status}`;
      return new ApiClientError(message, response.status, payload);
    }

    const textPayload = await response.text();
    return new ApiClientError(textPayload || `Request failed with status ${response.status}`, response.status, textPayload || undefined);
  }
}

const DEV_USER_ID_STORAGE_KEY = 'steadyai.dev-user-id';
const DEMO_ROLE_STORAGE_KEY = 'steadyai.demo-role';
const ALLOW_DEV_AUTH = process.env.NEXT_PUBLIC_ALLOW_DEV_AUTH === 'true';

function normalizeToken(token: string | undefined | null): string | undefined {
  const trimmed = token?.trim();
  if (!trimmed || trimmed.startsWith('demo-jwt-token-')) {
    return undefined;
  }
  return trimmed;
}

function stripTrailingSlash(url: string): string {
  return url.replace(/\/+$/, '');
}

function getDevUserId(): string | undefined {
  if (typeof window === 'undefined' || !ALLOW_DEV_AUTH) {
    return undefined;
  }

  const value = window.localStorage.getItem(DEV_USER_ID_STORAGE_KEY);
  return value?.trim() || undefined;
}

function getDevUserRole(): string | undefined {
  if (typeof window === 'undefined' || !ALLOW_DEV_AUTH) {
    return undefined;
  }

  const value = window.localStorage.getItem(DEMO_ROLE_STORAGE_KEY);
  return value?.trim() || undefined;
}
