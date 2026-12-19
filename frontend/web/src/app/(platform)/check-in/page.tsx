'use client';

import { useRequireAuth } from '@/auth';
import { DailyWellnessCheckIn } from '@/features/check-ins/DailyWellnessCheckIn';

export default function CheckInPage() {
  const { isHydrated, isAuthorized } = useRequireAuth();

  if (!isHydrated || !isAuthorized) {
    return <main className="mx-auto max-w-4xl p-6 text-sm text-gray-600">Checking authentication…</main>;
  }

  return (
    <DailyWellnessCheckIn />
  );
}
