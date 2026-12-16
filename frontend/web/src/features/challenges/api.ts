import type { ApiClient } from '@/lib/api';
import type { ChallengeCheckInRequest, ChallengeCheckInResponse, ChallengeSummary } from './types';

export function submitChallengeCheckIn(
  api: ApiClient,
  payload: ChallengeCheckInRequest
): Promise<ChallengeCheckInResponse> {
  return api.post<ChallengeCheckInResponse, ChallengeCheckInRequest>('/api/challenges/check-in', {
    body: payload
  });
}

export function getChallenges(api: import('@/lib/api').ApiClient): Promise<ChallengeSummary[]> {
  return api.get<ChallengeSummary[]>('/api/challenges');
}

export function joinChallenge(api: import('@/lib/api').ApiClient, challengeId: string): Promise<{ participation: { id: string } }> {
  return api.post<{ participation: { id: string } }>(`/api/challenges/${challengeId}/join`);
}

export function leaveChallenge(api: import('@/lib/api').ApiClient, challengeId: string): Promise<void> {
  return api.delete<void>(`/api/challenges/${challengeId}/join`);
}
