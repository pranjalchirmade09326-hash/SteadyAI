export type ChallengeCheckInStatus = 'COMPLETED' | 'PARTIAL' | 'SKIPPED';

export interface ChallengeCheckInRequest {
  status: ChallengeCheckInStatus;
  challengeId?: string;
}

export interface ChallengeCheckInCounts {
  total: number;
  completed: number;
  partial: number;
  skipped: number;
}

export interface ChallengeLatestCheckIn {
  date: string;
  status: ChallengeCheckInStatus;
}

export interface ChallengeCheckInResponse {
  participationId: string;
  challengeId: string;
  participationStatus: string;
  latestCheckIn?: ChallengeLatestCheckIn | null;
  counts: ChallengeCheckInCounts;
}

export type ChallengeCategory = 'FITNESS' | 'NUTRITION' | 'HYDRATION' | 'MENTAL_WELLNESS' | 'DAILY_CONSISTENCY';
export type ChallengeDifficulty = 'BEGINNER' | 'INTERMEDIATE' | 'ADVANCED';

export interface ChallengeSummary {
  id: string;
  title: string;
  description: string | null;
  dailyTaskDescription: string | null;
  category: ChallengeCategory;
  difficulty: ChallengeDifficulty;
  durationDays: number;
  reward: string | null;
  imageUrl: string | null;
  startsAt: string | null;
  endsAt: string | null;
  createdAt: string;
  group: { id: string; name: string };
  creator: { id: string; username: string; displayName: string | null };
  participations: Array<{
    status: string;
    createdAt: string;
    checkIns: Array<{ checkInDate: string; participationStatus: ChallengeCheckInStatus }>;
  }>;
  _count: { participations: number };
}
