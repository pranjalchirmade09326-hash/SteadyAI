'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { useAuth } from '@/auth';
import { createApiClient } from '@/lib/api';
import { getChallenges, joinChallenge, leaveChallenge } from '@/features/challenges/api';
import type { ChallengeCategory, ChallengeSummary } from '@/features/challenges/types';

const categories: Array<{ value: ChallengeCategory | 'ALL'; label: string }> = [
  { value: 'ALL', label: 'All challenges' },
  { value: 'FITNESS', label: 'Fitness' },
  { value: 'NUTRITION', label: 'Nutrition' },
  { value: 'HYDRATION', label: 'Hydration' },
  { value: 'MENTAL_WELLNESS', label: 'Mental wellness' },
  { value: 'DAILY_CONSISTENCY', label: 'Daily consistency' }
];

const categoryImages: Record<ChallengeCategory, string> = {
  FITNESS: 'https://images.unsplash.com/photo-1517836357463-d25dfeac3438?auto=format&fit=crop&w=960&q=85',
  NUTRITION: 'https://images.unsplash.com/photo-1490645935967-10de6ba17061?auto=format&fit=crop&w=960&q=85',
  HYDRATION: 'https://images.unsplash.com/photo-1548839140-29a749e1cf4d?auto=format&fit=crop&w=960&q=85',
  MENTAL_WELLNESS: 'https://images.unsplash.com/photo-1506126613408-eca07ce68773?auto=format&fit=crop&w=960&q=85',
  DAILY_CONSISTENCY: 'https://images.unsplash.com/photo-1500530855697-b586d89ba3ee?auto=format&fit=crop&w=960&q=85'
};

function categoryLabel(category: ChallengeCategory): string {
  return categories.find((item) => item.value === category)?.label ?? 'Wellness';
}

function daysRemaining(endDate: string | null): number | null {
  if (!endDate) return null;
  return Math.max(0, Math.ceil((new Date(endDate).getTime() - Date.now()) / 86_400_000));
}

function progressFor(challenge: ChallengeSummary): { done: number; percent: number } {
  const checkIns = challenge.participations?.[0]?.checkIns ?? [];
  const done = checkIns.filter((item) => item.participationStatus === 'COMPLETED').length;
  return { done, percent: Math.min(100, Math.round((done / Math.max(1, challenge.durationDays)) * 100)) };
}

export default function ChallengesPage() {
  const { token } = useAuth();
  const api = useMemo(() => createApiClient(token ?? undefined), [token]);
  const [challenges, setChallenges] = useState<ChallengeSummary[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [busyChallengeId, setBusyChallengeId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [category, setCategory] = useState<ChallengeCategory | 'ALL'>('ALL');
  const [sort, setSort] = useState<'popular' | 'newest' | 'ending'>('popular');

  const loadChallenges = useCallback(async () => {
    setError(null);
    try {
      setChallenges(await getChallenges(api));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not load challenges.');
    } finally {
      setIsLoading(false);
    }
  }, [api]);

  useEffect(() => {
    void loadChallenges();
  }, [loadChallenges]);

  const filtered = useMemo(() => {
    const term = query.trim().toLowerCase();
    const result = challenges.filter((challenge) => {
      const matchesCategory = category === 'ALL' || challenge.category === category;
      const matchesSearch = !term || `${challenge.title} ${challenge.description ?? ''} ${challenge.dailyTaskDescription ?? ''}`.toLowerCase().includes(term);
      return matchesCategory && matchesSearch;
    });
    result.sort((left, right) => {
      if (sort === 'newest') return new Date(right.createdAt).getTime() - new Date(left.createdAt).getTime();
      if (sort === 'ending') return (daysRemaining(left.endsAt) ?? Infinity) - (daysRemaining(right.endsAt) ?? Infinity);
      return right._count.participations - left._count.participations;
    });
    return result;
  }, [category, challenges, query, sort]);

  const joined = filtered.filter((challenge) => challenge.participations?.[0]?.status === 'JOINED');
  const discoverable = filtered.filter((challenge) => challenge.participations?.[0]?.status !== 'JOINED');

  async function toggleParticipation(challenge: ChallengeSummary, isJoined: boolean) {
    setBusyChallengeId(challenge.id);
    setError(null);
    setMessage(null);
    try {
      if (isJoined) {
        await leaveChallenge(api, challenge.id);
        setChallenges((current) => current.map((item) => item.id === challenge.id ? { ...item, participations: [] } : item));
        setMessage(`You left “${challenge.title}”. You can rejoin whenever it feels right.`);
      } else {
        await joinChallenge(api, challenge.id);
        setChallenges((current) => current.map((item) => item.id === challenge.id
          ? { ...item, participations: [{ status: 'JOINED', createdAt: new Date().toISOString(), checkIns: [] }] }
          : item));
        setMessage(`You joined “${challenge.title}”. Your first small step is ready.`);
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not update challenge participation.');
    } finally {
      setBusyChallengeId(null);
    }
  }

  return (
    <main className="mx-auto w-full max-w-7xl space-y-8 px-4 py-6 sm:px-6 lg:px-8">
      <header className="overflow-hidden rounded-3xl border border-[#ead9ca] bg-[#fffaf5] shadow-sm">
        <div className="grid gap-6 p-6 sm:p-9 lg:grid-cols-[1.4fr_0.6fr] lg:items-center">
          <div>
            <p className="text-xs font-bold uppercase tracking-[0.22em] text-[#8a4b22]">Small steps, together</p>
            <h1 className="mt-2 text-3xl font-bold tracking-tight text-[#1d140d] sm:text-4xl">Wellness challenges</h1>
            <p className="mt-3 max-w-2xl text-sm leading-6 text-[#5f5145]">
              Find a gentle structure that fits your life. Join a challenge, check in at your pace, and celebrate progress without pressure.
            </p>
          </div>
          <div className="rounded-2xl bg-[#1d140d] p-5 text-white">
            <p className="text-xs font-semibold uppercase tracking-wider text-[#f3c99f]">Your momentum</p>
            <p className="mt-2 text-3xl font-bold">{joined.length} <span className="text-base font-medium text-[#ead9ca]">joined</span></p>
            <p className="mt-1 text-sm text-[#ead9ca]">Every check-in is a meaningful step.</p>
          </div>
        </div>
      </header>

      <section className="grid gap-3 rounded-2xl border border-[#ead9ca] bg-white p-4 md:grid-cols-[1fr_auto]">
        <label>
          <span className="sr-only">Search challenges</span>
          <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search challenges or daily tasks"
            className="w-full rounded-xl border border-[#ead9ca] px-4 py-3 text-sm text-[#1d140d] outline-none focus:border-[#8a4b22] focus:ring-2 focus:ring-[#8a4b22]/20" />
        </label>
        <label className="flex items-center gap-2 text-sm text-[#5f5145]">
          <span className="shrink-0">Sort by</span>
          <select value={sort} onChange={(event) => setSort(event.target.value as typeof sort)}
            className="rounded-xl border border-[#ead9ca] bg-white px-3 py-3 text-sm">
            <option value="popular">Most joined</option>
            <option value="newest">Recently added</option>
            <option value="ending">Ending soon</option>
          </select>
        </label>
        <div className="flex gap-2 overflow-x-auto pb-1 md:col-span-2 md:flex-wrap">
          {categories.map((item) => (
            <button key={item.value} type="button" onClick={() => setCategory(item.value)}
              className={`shrink-0 rounded-full border px-4 py-2 text-sm font-medium transition ${category === item.value ? 'border-[#1d140d] bg-[#1d140d] text-white' : 'border-[#ead9ca] text-[#5f5145] hover:bg-[#fffaf5]'}`}>
              {item.label}
            </button>
          ))}
        </div>
      </section>

      {error ? <p role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">{error}</p> : null}
      {message ? <p role="status" className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">{message}</p> : null}

      {isLoading ? (
        <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-3" aria-label="Loading challenges">
          {[0, 1, 2].map((item) => <div key={item} className="h-[390px] animate-pulse rounded-3xl bg-white/80" />)}
        </div>
      ) : filtered.length === 0 ? (
        <div className="rounded-3xl border border-dashed border-[#d8c4b3] bg-white p-10 text-center">
          <h2 className="text-xl font-bold text-[#1d140d]">No challenges match just yet</h2>
          <p className="mt-2 text-sm text-[#5f5145]">Try another category or search term. Your next opportunity will be here.</p>
          <button type="button" onClick={() => { setCategory('ALL'); setQuery(''); }}
            className="mt-5 rounded-xl bg-[#1d140d] px-5 py-2.5 text-sm font-semibold text-white">Clear filters</button>
        </div>
      ) : (
        <>
          {joined.length > 0 ? (
            <section>
              <div className="mb-4 flex items-end justify-between gap-3">
                <div><p className="text-xs font-bold uppercase tracking-[0.2em] text-[#8a4b22]">Your path</p><h2 className="mt-1 text-2xl font-bold text-[#1d140d]">Joined challenges</h2></div>
                <span className="text-sm text-[#5f5145]">{joined.length} active</span>
              </div>
              <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
                {joined.map((challenge) => <ChallengeCard key={challenge.id} challenge={challenge} isJoined busy={busyChallengeId === challenge.id} onToggle={() => void toggleParticipation(challenge, true)} />)}
              </div>
            </section>
          ) : null}
          <section>
            <div className="mb-4 flex items-end justify-between gap-3">
              <div><p className="text-xs font-bold uppercase tracking-[0.2em] text-[#8a4b22]">Find your next step</p><h2 className="mt-1 text-2xl font-bold text-[#1d140d]">Discover challenges</h2></div>
              <span className="text-sm text-[#5f5145]">{discoverable.length} available</span>
            </div>
            {discoverable.length ? (
              <div className="grid gap-5 md:grid-cols-2 xl:grid-cols-3">
                {discoverable.map((challenge) => <ChallengeCard key={challenge.id} challenge={challenge} isJoined={false} busy={busyChallengeId === challenge.id} onToggle={() => void toggleParticipation(challenge, false)} />)}
              </div>
            ) : <p className="rounded-2xl bg-white p-6 text-sm text-[#5f5145]">You’re all caught up in this category. Try a different one when you’re ready.</p>}
          </section>
        </>
      )}
    </main>
  );
}

function ChallengeCard({ challenge, isJoined, busy, onToggle }: { challenge: ChallengeSummary; isJoined: boolean; busy: boolean; onToggle: () => void }) {
  const progress = progressFor(challenge);
  const endDays = daysRemaining(challenge.endsAt);
  const image = challenge.imageUrl || categoryImages[challenge.category];
  return (
    <article className="overflow-hidden rounded-3xl border border-[#ead9ca] bg-white shadow-sm transition hover:-translate-y-0.5 hover:shadow-md">
      <div className="relative h-40 bg-[#f3e7da]">
        <img src={image} alt="" className="h-full w-full object-cover" />
        <span className="absolute left-4 top-4 rounded-full bg-white/95 px-3 py-1 text-xs font-semibold text-[#4e4035]">{categoryLabel(challenge.category)}</span>
      </div>
      <div className="space-y-4 p-5">
        <div className="flex items-start justify-between gap-3">
          <div><h3 className="text-lg font-bold leading-snug text-[#1d140d]">{challenge.title}</h3><p className="mt-1 text-xs text-[#7a4b28]">{challenge.group.name}</p></div>
          <span className="shrink-0 rounded-full bg-[#fffaf5] px-2.5 py-1 text-xs font-semibold text-[#7a4b28]">{challenge.difficulty.toLowerCase()}</span>
        </div>
        <p className="line-clamp-3 min-h-[3.75rem] text-sm leading-5 text-[#5f5145]">{challenge.description || challenge.dailyTaskDescription || 'A supportive challenge to help you build a steady wellness routine.'}</p>
        <div className="grid grid-cols-2 gap-3 text-xs text-[#5f5145]">
          <p><span className="block font-semibold text-[#1d140d]">{challenge.durationDays} days</span>Duration</p>
          <p><span className="block font-semibold text-[#1d140d]">{challenge._count.participations} people</span>Joined</p>
          <p><span className="block font-semibold text-[#1d140d]">{challenge.startsAt ? new Date(challenge.startsAt).toLocaleDateString() : 'Open now'}</span>Starts</p>
          <p><span className="block font-semibold text-[#1d140d]">{endDays === null ? challenge.endsAt ? new Date(challenge.endsAt).toLocaleDateString() : 'Flexible' : `${endDays} days left`}</span>Ends</p>
        </div>
        {challenge.reward ? <p className="rounded-xl bg-[#fffaf5] px-3 py-2 text-xs text-[#7a4b28]"><span className="font-semibold">Milestone:</span> {challenge.reward}</p> : null}
        {isJoined ? (
          <div>
            <div className="mb-1 flex justify-between text-xs text-[#5f5145]"><span>Your progress</span><span>{progress.percent}% · {progress.done}/{challenge.durationDays} days</span></div>
            <div className="h-2 overflow-hidden rounded-full bg-[#f3e7da]"><div className="h-full rounded-full bg-[#7a4b28] transition-all" style={{ width: `${progress.percent}%` }} /></div>
          </div>
        ) : null}
        {challenge.dailyTaskDescription ? <p className="rounded-xl border border-[#ead9ca] p-3 text-xs leading-5 text-[#5f5145]"><span className="font-semibold text-[#1d140d]">Daily step: </span>{challenge.dailyTaskDescription}</p> : null}
        <div className="flex gap-2">
          <Link href={`/challenges/${challenge.id}`} className="flex-1 rounded-xl border border-[#d8c4b3] px-3 py-2.5 text-center text-sm font-semibold text-[#4e4035] transition hover:bg-[#fffaf5]">Details</Link>
          <button type="button" disabled={busy} onClick={onToggle} className={`flex-1 rounded-xl px-3 py-2.5 text-sm font-semibold transition disabled:opacity-60 ${isJoined ? 'border border-[#ead9ca] bg-[#fffaf5] text-[#5f5145] hover:bg-[#f3e7da]' : 'bg-[#1d140d] text-white hover:bg-[#7a4b28]'}`}>
            {busy ? 'Saving…' : isJoined ? 'Leave' : 'Join challenge'}
          </button>
        </div>
      </div>
    </article>
  );
}
