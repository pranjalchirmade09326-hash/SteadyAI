export type DailyMood = 'HAPPY' | 'ENERGETIC' | 'NEUTRAL' | 'STRESSED' | 'TIRED' | 'LOW';
export type DailyConsistency = 'COMPLETED' | 'PARTIAL' | 'SKIPPED';

export interface DailyWellnessEntry {
  id: string;
  entryDate: string;
  mood: DailyMood;
  waterIntakeMl: number;
  physicalActivity: boolean;
  healthyEating: boolean;
  sleepQuality: boolean;
  mindfulness: boolean;
  consistency: DailyConsistency;
  reflection: string | null;
  createdAt: string;
}

export interface DailyCheckInInput {
  mood: DailyMood;
  waterIntakeMl: number;
  physicalActivity: boolean;
  healthyEating: boolean;
  sleepQuality: boolean;
  mindfulness: boolean;
  consistency: DailyConsistency;
  reflection?: string;
}

export interface DailyCheckInHistory {
  items: DailyWellnessEntry[];
  today: string;
  weekly: { checkIns: number; days: number; percentage: number };
  monthly: { checkIns: number; days: number; percentage: number };
}
