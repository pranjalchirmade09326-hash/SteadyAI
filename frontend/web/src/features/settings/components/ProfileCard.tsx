'use client';

import { useEffect, useMemo, useState } from 'react';
import { useAuth } from '@/auth';
import { createApiClient } from '@/lib/api';

interface AccountSettings {
  displayName: string | null;
  email: string;
  avatarUrl: string | null;
  age: number | null;
  primaryGoal: string | null;
  experienceLevel: string | null;
  activityLevel: string | null;
  timeAvailability: string | null;
  dietaryPreferences: string[];
  wellnessInterests: string[];
}

const fieldClass = 'mt-1 w-full rounded-xl border border-[#ead9ca] bg-white px-3 py-2.5 text-sm text-[#1d140d] outline-none focus:border-[#8a4b22] focus:ring-2 focus:ring-[#8a4b22]/20';

export function ProfileCard() {
  const { token } = useAuth();
  const api = useMemo(() => createApiClient(token ?? undefined), [token]);
  const [settings, setSettings] = useState<AccountSettings | null>(null);
  const [dietaryText, setDietaryText] = useState('');
  const [interestsText, setInterestsText] = useState('');
  const [isLoading, setIsLoading] = useState(true);
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    let active = true;
    api.get<AccountSettings>('/api/user/settings')
      .then((result) => {
        if (!active) return;
        setSettings(result);
        setDietaryText(result.dietaryPreferences.join(', '));
        setInterestsText(result.wellnessInterests.join(', '));
      })
      .catch((cause) => {
        if (active) setError(cause instanceof Error ? cause.message : 'Could not load profile settings.');
      })
      .finally(() => {
        if (active) setIsLoading(false);
      });
    return () => { active = false; };
  }, [api]);

  function update<K extends keyof AccountSettings>(key: K, value: AccountSettings[K]) {
    setSettings((current) => current ? { ...current, [key]: value } : current);
    setSaved(false);
  }

  async function saveProfile(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!settings) return;
    setIsSaving(true);
    setError(null);
    setSaved(false);
    try {
      const updated = await api.patch<AccountSettings, Partial<AccountSettings>>('/api/user/settings', {
        body: {
          ...settings,
          dietaryPreferences: splitList(dietaryText),
          wellnessInterests: splitList(interestsText)
        }
      });
      setSettings(updated);
      setDietaryText(updated.dietaryPreferences.join(', '));
      setInterestsText(updated.wellnessInterests.join(', '));
      setSaved(true);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not save your profile.');
    } finally {
      setIsSaving(false);
    }
  }

  return (
    <section className="rounded-3xl border border-[#ead9ca] bg-white p-5 shadow-sm sm:p-6">
      <header className="mb-5 flex items-center gap-3">
        <div className="flex h-12 w-12 shrink-0 items-center justify-center overflow-hidden rounded-2xl bg-[#f3e7da] text-sm font-bold text-[#7a4b28]">
          {settings?.avatarUrl ? <img src={settings.avatarUrl} alt="Profile" className="h-full w-full object-cover" /> : initials(settings?.displayName || settings?.email || 'S')}
        </div>
        <div><h3 className="text-xl font-bold text-[#1d140d]">Profile & wellness preferences</h3><p className="text-sm text-[#5f5145]">Personalize your coaching context.</p></div>
      </header>
      {isLoading ? <div className="h-48 animate-pulse rounded-2xl bg-[#fffaf5]" /> : null}
      {error ? <p role="alert" className="mb-4 rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p> : null}
      {!isLoading && settings ? (
        <form onSubmit={saveProfile} className="grid gap-4 sm:grid-cols-2">
          <label className="text-sm font-medium text-[#4e4035]">Full name<input required maxLength={80} value={settings.displayName || ''} onChange={(event) => update('displayName', event.target.value)} className={fieldClass} /></label>
          <label className="text-sm font-medium text-[#4e4035]">Email<input required type="email" value={settings.email} onChange={(event) => update('email', event.target.value)} className={fieldClass} /></label>
          <label className="text-sm font-medium text-[#4e4035]">Age<input type="number" min={13} max={120} value={settings.age ?? ''} onChange={(event) => update('age', event.target.value ? Number(event.target.value) : null)} className={fieldClass} /></label>
          <label className="text-sm font-medium text-[#4e4035]">Profile photo URL<input type="url" placeholder="https://…" value={settings.avatarUrl || ''} onChange={(event) => update('avatarUrl', event.target.value || null)} className={fieldClass} /></label>
          <label className="text-sm font-medium text-[#4e4035]">Fitness goal<input maxLength={120} value={settings.primaryGoal || ''} onChange={(event) => update('primaryGoal', event.target.value || null)} className={fieldClass} /></label>
          <label className="text-sm font-medium text-[#4e4035]">Experience level<select value={settings.experienceLevel || ''} onChange={(event) => update('experienceLevel', event.target.value || null)} className={fieldClass}><option value="">Choose one</option><option value="Beginner">Beginner</option><option value="Intermediate">Intermediate</option><option value="Advanced">Advanced</option></select></label>
          <label className="text-sm font-medium text-[#4e4035]">Activity level<select value={settings.activityLevel || ''} onChange={(event) => update('activityLevel', event.target.value || null)} className={fieldClass}><option value="">Choose one</option><option value="Low">Low</option><option value="Moderate">Moderate</option><option value="High">High</option></select></label>
          <label className="text-sm font-medium text-[#4e4035]">Time availability<input maxLength={120} value={settings.timeAvailability || ''} onChange={(event) => update('timeAvailability', event.target.value || null)} placeholder="e.g. 30 minutes, 4 days/week" className={fieldClass} /></label>
          <label className="text-sm font-medium text-[#4e4035] sm:col-span-2">Dietary preferences<input value={dietaryText} onChange={(event) => { setDietaryText(event.target.value); setSaved(false); }} placeholder="Vegetarian, dairy-free" className={fieldClass} /><span className="mt-1 block text-xs font-normal text-[#7a4b28]">Separate preferences with commas.</span></label>
          <label className="text-sm font-medium text-[#4e4035] sm:col-span-2">Wellness interests<input value={interestsText} onChange={(event) => { setInterestsText(event.target.value); setSaved(false); }} placeholder="Strength, sleep, stress management" className={fieldClass} /><span className="mt-1 block text-xs font-normal text-[#7a4b28]">Used to tailor your AI coaching context.</span></label>
          <div className="flex items-center gap-3 sm:col-span-2">
            <button type="submit" disabled={isSaving} className="rounded-xl bg-[#1d140d] px-5 py-2.5 text-sm font-semibold text-white transition hover:bg-[#7a4b28] disabled:opacity-60">{isSaving ? 'Saving…' : 'Save profile'}</button>
            {saved ? <p role="status" className="text-sm text-emerald-700">Profile saved.</p> : null}
          </div>
        </form>
      ) : null}
    </section>
  );
}

function splitList(value: string): string[] {
  return [...new Set(value.split(',').map((item) => item.trim()).filter(Boolean))].slice(0, 20);
}

function initials(value: string): string {
  return value.split(/\s+/).map((part) => part[0]).join('').slice(0, 2).toUpperCase();
}
