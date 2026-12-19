'use client';

import { useEffect, useMemo, useState } from 'react';
import { useAuth } from '@/auth';
import { createApiClient } from '@/lib/api';

interface PrivacyPreferences {
  shareHealthData: boolean;
  personalizedRecommendations: boolean;
}

export function PrivacyCard() {
  const { token } = useAuth();
  const api = useMemo(() => createApiClient(token ?? undefined), [token]);
  const [preferences, setPreferences] = useState<PrivacyPreferences | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    let active = true;
    api.get<PrivacyPreferences>('/api/user/settings')
      .then((result) => { if (active) setPreferences(result); })
      .catch((cause) => { if (active) setError(cause instanceof Error ? cause.message : 'Could not load privacy settings.'); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [api]);

  async function save() {
    if (!preferences) return;
    setSaving(true);
    setError(null);
    setSaved(false);
    try {
      await api.patch('/api/user/settings', { body: preferences });
      setSaved(true);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not save privacy settings.');
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="rounded-3xl border border-[#ead9ca] bg-white p-5 shadow-sm sm:p-6">
      <h3 className="text-xl font-bold text-[#1d140d]">Privacy & data</h3>
      <p className="mt-1 text-sm leading-6 text-[#5f5145]">Your profile preferences are private to your account and can be changed at any time.</p>
      {loading ? <div className="mt-4 h-28 animate-pulse rounded-2xl bg-[#fffaf5]" /> : null}
      {error ? <p role="alert" className="mt-4 rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p> : null}
      {preferences ? (
        <div className="mt-4 space-y-3">
          <label className="flex cursor-pointer items-start justify-between gap-4 rounded-2xl border border-[#ead9ca] p-4">
            <span><span className="block text-sm font-semibold text-[#1d140d]">Personalized recommendations</span><span className="mt-1 block text-xs text-[#5f5145]">Use your saved wellness goals and preferences to tailor suggestions.</span></span>
            <input type="checkbox" checked={preferences.personalizedRecommendations} onChange={(event) => {
              setPreferences((current) => current ? { ...current, personalizedRecommendations: event.target.checked } : current);
              setSaved(false);
            }} className="mt-1 h-4 w-4 accent-[#7a4b28]" />
          </label>
          <label className="flex cursor-pointer items-start justify-between gap-4 rounded-2xl border border-[#ead9ca] p-4">
            <span><span className="block text-sm font-semibold text-[#1d140d]">Use connected health data</span><span className="mt-1 block text-xs text-[#5f5145]">Allow connected health records to inform coaching when a provider is linked.</span></span>
            <input type="checkbox" checked={preferences.shareHealthData} onChange={(event) => {
              setPreferences((current) => current ? { ...current, shareHealthData: event.target.checked } : current);
              setSaved(false);
            }} className="mt-1 h-4 w-4 accent-[#7a4b28]" />
          </label>
          <div className="flex items-center gap-3 pt-1">
            <button type="button" onClick={() => void save()} disabled={saving} className="rounded-xl bg-[#1d140d] px-5 py-2.5 text-sm font-semibold text-white hover:bg-[#7a4b28] disabled:opacity-60">{saving ? 'Saving…' : 'Save privacy settings'}</button>
            {saved ? <span role="status" className="text-sm text-emerald-700">Preferences saved.</span> : null}
          </div>
        </div>
      ) : null}
    </section>
  );
}
