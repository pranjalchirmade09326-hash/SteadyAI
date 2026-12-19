'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import { useAuth } from '@/auth';
import { createApiClient } from '@/lib/api';
import { joinChallenge, leaveChallenge, submitChallengeCheckIn } from '@/features/challenges/api';
import type { ChallengeCheckInStatus, ChallengeSummary } from '@/features/challenges/types';

type ChallengeDetail = ChallengeSummary & {
  status: string;
};

const checkInOptions: Array<{ status: ChallengeCheckInStatus; label: string }> = [
  { status: 'COMPLETED', label: 'Completed' },
  { status: 'PARTIAL', label: 'Partly' },
  { status: 'SKIPPED', label: 'Not today' }
];

export default function ChallengeDetailsPage() {
  const params = useParams();
  const challengeId = params.id as string;
  const { token } = useAuth();
  const api = useMemo(() => createApiClient(token ?? undefined), [token]);
  const [challenge, setChallenge] = useState<ChallengeDetail | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadChallenge = useCallback(async () => {
    try {
      const data = await api.get<ChallengeDetail>(`/api/challenges/${challengeId}`);
      setChallenge(data);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not load this challenge.');
    } finally {
      setIsLoading(false);
    }
  }, [api, challengeId]);

  useEffect(() => {
    void loadChallenge();
  }, [loadChallenge]);

  const participation = challenge?.participations?.[0];
  const isJoined = participation?.status === 'JOINED';
  const today = new Date().toISOString().slice(0, 10);
  const todayCheckIn = participation?.checkIns?.find((item) => item.checkInDate.slice(0, 10) === today);
  const completedDays = participation?.checkIns?.filter((item) => item.participationStatus === 'COMPLETED').length ?? 0;
  const progress = challenge ? Math.min(100, Math.round((completedDays / Math.max(1, challenge.durationDays)) * 100)) : 0;

  async function toggleJoin() {
    if (!challenge) return;
    setIsSaving(true);
    setError(null);
    setNotice(null);
    try {
      if (isJoined) {
        await leaveChallenge(api, challenge.id);
        setChallenge((current) => current ? { ...current, participations: [] } : current);
        setNotice('You left the challenge. You can rejoin whenever you’re ready.');
      } else {
        await joinChallenge(api, challenge.id);
        await loadChallenge();
        setNotice('You’re in. Start with one small step today.');
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not update your participation.');
    } finally {
      setIsSaving(false);
    }
  }

  async function checkIn(status: ChallengeCheckInStatus) {
    if (!challenge) return;
    setIsSaving(true);
    setError(null);
    setNotice(null);
    try {
      await submitChallengeCheckIn(api, { challengeId: challenge.id, status });
      await loadChallenge();
      setNotice(status === 'COMPLETED' ? 'Task complete. Nice work showing up.' : status === 'PARTIAL' ? 'Your partial progress counts, too.' : 'Thanks for checking in. There’s always another day.');
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not save your task check-in.');
    } finally {
      setIsSaving(false);
    }
  }

  if (isLoading) {
    return <main className="mx-auto max-w-4xl animate-pulse space-y-4 px-4 py-8"><div className="h-10 w-48 rounded bg-[#ead9ca]" /><div className="h-80 rounded-3xl bg-white" /></main>;
  }

  if (!challenge) {
    return <main className="mx-auto max-w-4xl px-4 py-8"><div role="alert" className="rounded-3xl border border-[#ead9ca] bg-white p-8 text-center"><p className="text-[#5f5145]">{error || 'Challenge not found.'}</p><Link href="/challenges" className="mt-4 inline-block font-semibold text-[#7a4b28]">Back to challenges</Link></div></main>;
  }

  return (
    <main className="mx-auto max-w-5xl space-y-5 px-4 py-6 sm:px-6 lg:px-8">
      <Link href="/challenges" className="inline-flex rounded-full border border-[#d8c4b3] bg-white px-4 py-2 text-sm font-semibold text-[#4e4035] hover:bg-[#fffaf5]">← All challenges</Link>
      {error ? <p role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">{error}</p> : null}
      {notice ? <p role="status" className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">{notice}</p> : null}

      <article className="overflow-hidden rounded-3xl border border-[#ead9ca] bg-white shadow-sm">
        <div className="relative h-52 bg-[#f3e7da] sm:h-72">
          {challenge.imageUrl ? <img src={challenge.imageUrl} alt="" className="h-full w-full object-cover" /> : <div className="h-full bg-gradient-to-br from-[#ead9ca] to-[#fffaf5]" />}
          <span className="absolute left-5 top-5 rounded-full bg-white/95 px-3 py-1 text-xs font-semibold text-[#4e4035]">{challenge.category.replaceAll('_', ' ').toLowerCase()}</span>
        </div>
        <div className="space-y-6 p-5 sm:p-8">
          <header className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
            <div>
              <p className="text-xs font-bold uppercase tracking-[0.2em] text-[#8a4b22]">{challenge.group.name}</p>
              <h1 className="mt-2 text-3xl font-bold tracking-tight text-[#1d140d] sm:text-4xl">{challenge.title}</h1>
              <p className="mt-2 text-sm text-[#5f5145]">{challenge.durationDays} days · {challenge.difficulty.toLowerCase()} · Hosted by {challenge.creator.displayName || challenge.creator.username}</p>
            </div>
            <button type="button" disabled={isSaving} onClick={() => void toggleJoin()}
              className={`shrink-0 rounded-xl px-5 py-3 text-sm font-semibold transition disabled:opacity-60 ${isJoined ? 'border border-[#ead9ca] bg-[#fffaf5] text-[#4e4035] hover:bg-[#f3e7da]' : 'bg-[#1d140d] text-white hover:bg-[#7a4b28]'}`}>
              {isSaving ? 'Saving…' : isJoined ? 'Leave challenge' : 'Join challenge'}
            </button>
          </header>

          <p className="max-w-3xl text-sm leading-7 text-[#5f5145]">{challenge.description}</p>

          <div className="grid gap-3 sm:grid-cols-3">
            <DetailStat label="Starts" value={challenge.startsAt ? new Date(challenge.startsAt).toLocaleDateString() : 'Open now'} />
            <DetailStat label="Ends" value={challenge.endsAt ? new Date(challenge.endsAt).toLocaleDateString() : 'Flexible'} />
            <DetailStat label="Reward" value={challenge.reward || 'A steadier routine'} />
          </div>

          {isJoined ? (
            <section className="rounded-2xl bg-[#fffaf5] p-5">
              <div className="flex items-center justify-between gap-3">
                <h2 className="font-bold text-[#1d140d]">{progress === 100 ? 'Challenge complete' : 'Your progress'}</h2>
                <span className="text-sm font-semibold text-[#7a4b28]">{progress}% · {completedDays}/{challenge.durationDays} completed days</span>
              </div>
              <div className="mt-3 h-2.5 overflow-hidden rounded-full bg-[#ead9ca]"><div className="h-full rounded-full bg-[#7a4b28] transition-all" style={{ width: `${progress}%` }} /></div>
              <p className="mt-3 text-sm text-[#5f5145]">{challenge.dailyTaskDescription || 'Choose one small action that supports your goal today.'}</p>
              {todayCheckIn ? <p className="mt-4 rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">Today’s task: {todayCheckIn.participationStatus.toLowerCase()}.</p> : (
                <div className="mt-4 flex flex-wrap gap-2">
                  {checkInOptions.map((option) => (
                    <button key={option.status} type="button" disabled={isSaving} onClick={() => void checkIn(option.status)}
                      className="rounded-xl border border-[#d8c4b3] bg-white px-4 py-2.5 text-sm font-semibold text-[#4e4035] transition hover:bg-[#f3e7da] disabled:opacity-60">
                      {isSaving ? 'Saving…' : option.label}
                    </button>
                  ))}
                </div>
              )}
            </section>
          ) : null}
        </div>
      </article>
    </main>
  );
}

function DetailStat({ label, value }: { label: string; value: string }) {
  return <div className="rounded-xl border border-[#ead9ca] p-4"><p className="text-xs font-semibold uppercase tracking-wide text-[#7a4b28]">{label}</p><p className="mt-1 text-sm font-semibold text-[#1d140d]">{value}</p></div>;
}
