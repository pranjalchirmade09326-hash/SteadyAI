'use client';

import { useEffect, useMemo, useState } from 'react';
import { useAuth } from '@/auth';
import { createApiClient } from '@/lib/api';
import { createDailyCheckIn, getDailyCheckInHistory } from './api';
import type { DailyCheckInHistory, DailyCheckInInput, DailyConsistency, DailyMood, DailyWellnessEntry } from './types';

const moods: Array<{ value: DailyMood; label: string }> = [
  { value: 'HAPPY', label: 'Happy' },
  { value: 'ENERGETIC', label: 'Energetic' },
  { value: 'NEUTRAL', label: 'Neutral' },
  { value: 'STRESSED', label: 'Stressed' },
  { value: 'TIRED', label: 'Tired' },
  { value: 'LOW', label: 'Low' }
];

const habits = [
  { key: 'physicalActivity', label: 'Physical activity' },
  { key: 'healthyEating', label: 'Nourishing meals' },
  { key: 'sleepQuality', label: 'Restful sleep' },
  { key: 'mindfulness', label: 'Mindfulness' }
] as const;

const reflections = [
  'What felt supportive today?',
  'What is one small thing you want to carry into tomorrow?',
  'What would you like to give yourself credit for?'
];

type HabitKey = (typeof habits)[number]['key'];

export function DailyWellnessCheckIn() {
  const { token } = useAuth();
  const api = useMemo(() => createApiClient(token ?? undefined), [token]);
  const [history, setHistory] = useState<DailyCheckInHistory | null>(null);
  const [mood, setMood] = useState<DailyMood | null>(null);
  const [consistency, setConsistency] = useState<DailyConsistency | null>(null);
  const [waterIntakeMl, setWaterIntakeMl] = useState(0);
  const [habitValues, setHabitValues] = useState<Record<HabitKey, boolean>>({
    physicalActivity: false,
    healthyEating: false,
    sleepQuality: false,
    mindfulness: false
  });
  const [reflection, setReflection] = useState('');
  const [selectedEntry, setSelectedEntry] = useState<DailyWellnessEntry | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    getDailyCheckInHistory(api)
      .then((result) => {
        if (active) setHistory(result);
      })
      .catch((cause) => {
        if (active) setError(cause instanceof Error ? cause.message : 'Could not load your check-in history.');
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });
    return () => {
      active = false;
    };
  }, [api]);

  const todayEntry = history?.items.find((entry) => entry.entryDate.slice(0, 10) === history.today);

  async function submitCheckIn(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!mood || !consistency) {
      setError('Choose a mood and daily consistency before saving.');
      return;
    }

    setError(null);
    setSuccess(null);
    setIsSaving(true);
    const input: DailyCheckInInput = {
      mood,
      consistency,
      waterIntakeMl,
      ...habitValues,
      reflection: reflection.trim() || undefined
    };
    try {
      const { item } = await createDailyCheckIn(api, input);
      const refreshed = await getDailyCheckInHistory(api);
      setHistory(refreshed);
      setSelectedEntry(item);
      setSuccess('Your check-in is saved. Thanks for taking a moment for yourself.');
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not save your check-in.');
    } finally {
      setIsSaving(false);
    }
  }

  const calendarDays = useMemo(() => {
    const base = history?.today ? new Date(`${history.today}T00:00:00.000Z`) : new Date();
    const first = new Date(base);
    first.setUTCDate(first.getUTCDate() - 34 - first.getUTCDay());
    return Array.from({ length: 42 }, (_, index) => {
      const date = new Date(first);
      date.setUTCDate(first.getUTCDate() + index);
      return date.toISOString().slice(0, 10);
    });
  }, [history?.today]);

  const entryByDate = useMemo(
    () => new Map(history?.items.map((entry) => [entry.entryDate.slice(0, 10), entry]) ?? []),
    [history?.items]
  );

  function applyReflectionPrompt(prompt: string) {
    setReflection((current) => (current.trim() ? `${current.trim()}\n${prompt} ` : `${prompt} `));
  }

  return (
    <div className="mx-auto w-full max-w-6xl space-y-6 px-4 py-6 sm:px-6 lg:px-8">
      <header className="rounded-3xl border border-[#ead9ca] bg-[#fffaf5] p-6 shadow-sm sm:p-8">
        <p className="text-xs font-bold uppercase tracking-[0.22em] text-[#8a4b22]">Daily wellness</p>
        <h1 className="mt-2 text-3xl font-bold tracking-tight text-[#1d140d] sm:text-4xl">A small check-in, for you</h1>
        <p className="mt-3 max-w-2xl text-sm leading-6 text-[#5f5145]">
          Notice how today felt and what supported you. Every entry is useful; there are no streaks to lose and no perfect days required.
        </p>
      </header>

      {error ? <p role="alert" className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">{error}</p> : null}
      {success ? <p role="status" className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">{success}</p> : null}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.35fr)_minmax(280px,0.65fr)]">
        <section className="rounded-3xl border border-[#ead9ca] bg-white p-5 shadow-sm sm:p-7">
          <div className="mb-6 flex items-start justify-between gap-3">
            <div>
              <h2 className="text-xl font-bold text-[#1d140d]">Today&apos;s check-in</h2>
              <p className="mt-1 text-sm text-[#5f5145]">Usually takes less than a minute.</p>
            </div>
            {todayEntry ? <span className="rounded-full bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-800">Saved today</span> : null}
          </div>

          {isLoading ? (
            <div className="animate-pulse space-y-4" aria-label="Loading check-in">
              <div className="h-20 rounded-xl bg-[#f3e7da]" />
              <div className="h-28 rounded-xl bg-[#f3e7da]" />
              <div className="h-32 rounded-xl bg-[#f3e7da]" />
            </div>
          ) : todayEntry ? (
            <div className="space-y-5">
              <div className="rounded-2xl bg-[#fffaf5] p-5">
                <p className="text-sm font-semibold text-[#1d140d]">You checked in as feeling {todayEntry.mood.toLowerCase()}.</p>
                <p className="mt-2 text-sm text-[#5f5145]">
                  Water: {(todayEntry.waterIntakeMl / 1000).toFixed(1)} L · {[
                    todayEntry.physicalActivity && 'movement',
                    todayEntry.healthyEating && 'nourishing meals',
                    todayEntry.sleepQuality && 'rest',
                    todayEntry.mindfulness && 'mindfulness'
                  ].filter(Boolean).join(', ') || 'a quiet day for habits'}
                </p>
                {todayEntry.reflection ? <p className="mt-3 whitespace-pre-wrap text-sm italic text-[#5f5145]">&ldquo;{todayEntry.reflection}&rdquo;</p> : null}
              </div>
              <p className="text-sm text-[#5f5145]">Your entry is safely saved. You can come back tomorrow whenever it works for you.</p>
            </div>
          ) : (
            <form onSubmit={submitCheckIn} className="space-y-6">
              <fieldset>
                <legend className="mb-3 text-sm font-semibold text-[#1d140d]">How are you feeling?</legend>
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                  {moods.map((item) => (
                    <button key={item.value} type="button" onClick={() => setMood(item.value)} aria-pressed={mood === item.value}
                      className={`rounded-xl border px-3 py-3 text-sm font-medium transition ${mood === item.value ? 'border-[#7a4b28] bg-[#f3e7da] text-[#1d140d]' : 'border-[#ead9ca] text-[#5f5145] hover:bg-[#fffaf5]'}`}>
                      {item.label}
                    </button>
                  ))}
                </div>
              </fieldset>

              <fieldset>
                <legend className="mb-3 text-sm font-semibold text-[#1d140d]">Habits that supported you</legend>
                <div className="grid gap-2 sm:grid-cols-2">
                  <label className="flex items-center justify-between gap-3 rounded-xl border border-[#ead9ca] p-3 text-sm text-[#4e4035]">
                    <span>Water intake (mL)</span>
                    <input type="number" min={0} max={20000} step={100} value={waterIntakeMl} onChange={(event) => setWaterIntakeMl(Math.max(0, Math.min(20000, Number(event.target.value))))}
                      className="w-24 rounded-lg border border-[#ead9ca] px-2 py-1.5 text-right" />
                  </label>
                  {habits.map((habit) => (
                    <label key={habit.key} className="flex cursor-pointer items-center gap-3 rounded-xl border border-[#ead9ca] p-3 text-sm text-[#4e4035] hover:bg-[#fffaf5]">
                      <input type="checkbox" checked={habitValues[habit.key]} onChange={(event) => setHabitValues((current) => ({ ...current, [habit.key]: event.target.checked }))}
                        className="h-4 w-4 accent-[#7a4b28]" />
                      {habit.label}
                    </label>
                  ))}
                </div>
              </fieldset>

              <fieldset>
                <legend className="mb-3 text-sm font-semibold text-[#1d140d]">How did your day go?</legend>
                <div className="grid grid-cols-3 gap-2">
                  {([
                    ['COMPLETED', 'Completed'],
                    ['PARTIAL', 'Partly'],
                    ['SKIPPED', 'Not today']
                  ] as const).map(([value, label]) => (
                    <button key={value} type="button" aria-pressed={consistency === value} onClick={() => setConsistency(value)}
                      className={`rounded-xl border px-2 py-3 text-sm font-semibold transition ${consistency === value ? 'border-[#7a4b28] bg-[#1d140d] text-white' : 'border-[#ead9ca] text-[#5f5145] hover:bg-[#fffaf5]'}`}>
                      {label}
                    </button>
                  ))}
                </div>
              </fieldset>

              <div>
                <label htmlFor="daily-reflection" className="mb-2 block text-sm font-semibold text-[#1d140d]">A short reflection <span className="font-normal text-[#7a4b28]">(optional)</span></label>
                <div className="mb-2 flex flex-wrap gap-2">
                  {reflections.map((prompt) => (
                    <button key={prompt} type="button" onClick={() => applyReflectionPrompt(prompt)}
                      className="rounded-full border border-[#ead9ca] px-3 py-1.5 text-xs text-[#5f5145] transition hover:bg-[#fffaf5]">{prompt}</button>
                  ))}
                </div>
                <textarea id="daily-reflection" value={reflection} maxLength={500} onChange={(event) => setReflection(event.target.value)}
                  rows={3} placeholder="Write a few words, or leave this blank."
                  className="w-full rounded-xl border border-[#ead9ca] p-3 text-sm text-[#1d140d] outline-none focus:border-[#8a4b22] focus:ring-2 focus:ring-[#8a4b22]/20" />
                <p className="mt-1 text-right text-xs text-[#7a4b28]">{reflection.length}/500</p>
              </div>
              <button type="submit" disabled={isSaving || !mood || !consistency}
                className="w-full rounded-xl bg-[#1d140d] px-5 py-3 text-sm font-semibold text-white transition hover:bg-[#7a4b28] disabled:cursor-not-allowed disabled:opacity-50 sm:w-auto">
                {isSaving ? 'Saving your check-in…' : 'Save today’s check-in'}
              </button>
            </form>
          )}
        </section>

        <aside className="space-y-6">
          <section className="rounded-3xl border border-[#ead9ca] bg-white p-5 shadow-sm">
            <h2 className="text-lg font-bold text-[#1d140d]">Gentle progress</h2>
            <p className="mt-1 text-sm text-[#5f5145]">Showing up when you can is what matters.</p>
            <div className="mt-5 grid grid-cols-2 gap-3">
              <ProgressStat label="This week" value={history?.weekly.percentage ?? 0} count={history?.weekly.checkIns ?? 0} days={7} />
              <ProgressStat label="This month" value={history?.monthly.percentage ?? 0} count={history?.monthly.checkIns ?? 0} days={30} />
            </div>
          </section>
          <section className="rounded-3xl border border-[#ead9ca] bg-white p-5 shadow-sm">
            <div className="flex items-start justify-between gap-2">
              <div>
                <h2 className="text-lg font-bold text-[#1d140d]">Your recent days</h2>
                <p className="mt-1 text-sm text-[#5f5145]">Select a marked day to revisit your entry.</p>
              </div>
              <span className="pt-1 text-xs text-[#7a4b28]">{history?.items.length ?? 0} entries</span>
            </div>
            <div className="mt-4 grid grid-cols-7 gap-1 text-center">
              {['S', 'M', 'T', 'W', 'T', 'F', 'S'].map((day, index) => <span key={`${day}-${index}`} className="pb-1 text-[11px] font-semibold text-[#7a4b28]">{day}</span>)}
              {calendarDays.map((date) => {
                const entry = entryByDate.get(date);
                const isCurrentMonth = date.slice(0, 7) === history?.today.slice(0, 7);
                return (
                  <button key={date} type="button" disabled={!entry} onClick={() => setSelectedEntry(entry ?? null)}
                    aria-label={`${date}${entry ? `, ${entry.mood.toLowerCase()} check-in` : ', no check-in'}`}
                    className={`relative aspect-square rounded-lg text-xs transition ${entry ? 'bg-[#f3e7da] font-semibold text-[#4e4035] hover:bg-[#ead9ca]' : 'text-[#b8a89b]'} ${!isCurrentMonth ? 'opacity-45' : ''} ${selectedEntry?.id === entry?.id && entry ? 'ring-2 ring-[#8a4b22]' : ''}`}>
                    {Number(date.slice(-2))}
                    {entry ? <span className="absolute bottom-1 left-1/2 h-1 w-1 -translate-x-1/2 rounded-full bg-[#8a4b22]" /> : null}
                  </button>
                );
              })}
            </div>
            {selectedEntry ? (
              <div className="mt-4 rounded-xl bg-[#fffaf5] p-3">
                <p className="text-xs font-semibold text-[#7a4b28]">{new Date(`${selectedEntry.entryDate.slice(0, 10)}T00:00:00.000Z`).toLocaleDateString(undefined, { dateStyle: 'medium', timeZone: 'UTC' })}</p>
                <p className="mt-1 text-sm font-semibold text-[#1d140d]">Mood: {selectedEntry.mood.toLowerCase()}</p>
                <p className="mt-1 text-xs text-[#5f5145]">{selectedEntry.reflection || 'No reflection saved for this day.'}</p>
              </div>
            ) : null}
          </section>
        </aside>
      </div>
    </div>
  );
}

function ProgressStat({ label, value, count, days }: { label: string; value: number; count: number; days: number }) {
  return (
    <div className="rounded-2xl bg-[#fffaf5] p-4">
      <p className="text-xs font-semibold text-[#7a4b28]">{label}</p>
      <p className="mt-2 text-2xl font-bold text-[#1d140d]">{value}%</p>
      <div className="mt-2 h-2 overflow-hidden rounded-full bg-[#ead9ca]">
        <div className="h-full rounded-full bg-[#7a4b28] transition-all" style={{ width: `${value}%` }} />
      </div>
      <p className="mt-2 text-xs text-[#5f5145]">{count} of {days} days checked in</p>
    </div>
  );
}
