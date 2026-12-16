import type { ApiClient } from '@/lib/api';
import type { DailyCheckInHistory, DailyCheckInInput, DailyWellnessEntry } from './types';

export function getDailyCheckInHistory(api: ApiClient): Promise<DailyCheckInHistory> {
  return api.get<DailyCheckInHistory>('/api/check-ins');
}

export function createDailyCheckIn(api: ApiClient, input: DailyCheckInInput): Promise<{ item: DailyWellnessEntry }> {
  return api.post<{ item: DailyWellnessEntry }, DailyCheckInInput>('/api/check-ins', { body: input });
}
