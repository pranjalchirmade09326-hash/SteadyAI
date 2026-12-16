'use client';

import { useEffect, useMemo, useState } from 'react';
import { useAuth } from '@/auth';
import { createApiClient } from '@/lib/api';

type NotificationPreferences = {
  dailyCheckInReminder: boolean;
  weeklyReflection: boolean;
  communityReplies: boolean;
  emailNotifications: boolean;
  pushNotifications: boolean;
  challengeUpdates: boolean;
  aiRecommendations: boolean;
};

const labels: Array<{ key: keyof NotificationPreferences; label: string; detail: string }> = [
  { key: 'emailNotifications', label: 'Email notifications', detail: 'Product updates and account messages.' },
  { key: 'pushNotifications', label: 'Push notifications', detail: 'Saved preference; delivery depends on browser/device support.' },
  { key: 'dailyCheckInReminder', label: 'Daily check-in reminder', detail: 'A gentle reminder to pause and reflect.' },
  { key: 'challengeUpdates', label: 'Challenge updates', detail: 'Updates about challenges you have joined.' },
  { key: 'aiRecommendations', label: 'AI recommendations', detail: 'Contextual wellness and nutrition suggestions.' },
  { key: 'weeklyReflection', label: 'Weekly reflection', detail: 'A weekly summary of your progress.' },
  { key: 'communityReplies', label: 'Community replies', detail: 'When someone responds to your posts.' }
];

export function NotificationsCard() {
  const { token } = useAuth();
  const api = useMemo(() => createApiClient(token ?? undefined), [token]);
  const [preferences, setPreferences] = useState<NotificationPreferences | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    let active = true;
    api.get<{ notifications: NotificationPreferences }>('/api/user/settings')
      .then((result) => { if (active) setPreferences(result.notifications); })
      .catch((cause) => { if (active) setError(cause instanceof Error ? cause.message : 'Could not load notification preferences.'); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [api]);

  async function save() {
    if (!preferences) return;
    setSaving(true);
    setError(null);
    setSaved(false);
    try {
      const result = await api.patch<{ notifications: NotificationPreferences }, { notifications: NotificationPreferences }>('/api/user/settings', {
        body: { notifications: preferences }
      });
      setPreferences(result.notifications);
      setSaved(true);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not save notification preferences.');
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="rounded-3xl border border-[#ead9ca] bg-white p-5 shadow-sm sm:p-6">
      <h3 className="text-xl font-bold text-[#1d140d]">Notifications</h3>
      <p className="mt-1 text-sm text-[#5f5145]">Choose which updates you would like to receive.</p>
      {loading ? <div className="mt-4 h-40 animate-pulse rounded-2xl bg-[#fffaf5]" /> : null}
      {error ? <p role="alert" className="mt-4 rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p> : null}
      {preferences ? (
        <div className="mt-4 space-y-2">
          {labels.map((item) => (
            <label key={item.key} className="flex cursor-pointer items-start justify-between gap-4 rounded-2xl border border-[#ead9ca] p-4 transition hover:bg-[#fffaf5]">
              <span><span className="block text-sm font-semibold text-[#1d140d]">{item.label}</span><span className="mt-1 block text-xs text-[#5f5145]">{item.detail}</span></span>
              <input type="checkbox" checked={preferences[item.key]} onChange={(event) => {
                setPreferences((current) => current ? { ...current, [item.key]: event.target.checked } : current);
                setSaved(false);
              }} className="mt-1 h-4 w-4 shrink-0 accent-[#7a4b28]" />
            </label>
          ))}
          <div className="flex items-center gap-3 pt-2">
            <button type="button" onClick={() => void save()} disabled={saving} className="rounded-xl bg-[#1d140d] px-5 py-2.5 text-sm font-semibold text-white hover:bg-[#7a4b28] disabled:opacity-60">{saving ? 'Saving…' : 'Save notification settings'}</button>
            {saved ? <span role="status" className="text-sm text-emerald-700">Preferences saved.</span> : null}
          </div>
        </div>
      ) : null}
    </section>
  );
}
