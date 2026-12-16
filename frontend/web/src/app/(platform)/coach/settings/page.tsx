'use client';

import { usePlatformContext } from '@/features/platform/PlatformProvider';
import { UserRole } from '@/lib/api';
import { useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import { CoachPageLayout, CoachPageLoading } from '@/features/coach/components/CoachPageLayout';

export default function CoachSettingsPage() {
  const { workspace, userIdentity, isLoading } = usePlatformContext();
  const router = useRouter();

  const [organizationName, setOrganizationName] = useState('Apex Performance Coaching');
  const [specialty, setSpecialty] = useState('Strength & Lifestyle Coaching');
  const [certification, setCertification] = useState('NASM-CPT-94821');
  const [adherenceThreshold, setAdherenceThreshold] = useState(70);
  const [missedLogsThreshold, setMissedLogsThreshold] = useState(2);
  const [acceptingClients, setAcceptingClients] = useState(true);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);

  // Role Access Guard
  useEffect(() => {
    if (!isLoading && workspace.role !== UserRole.COACH && workspace.role !== UserRole.ADMIN) {
      router.replace('/dashboard');
    }
  }, [isLoading, router, workspace.role]);

  if (isLoading || (workspace.role !== UserRole.COACH && workspace.role !== UserRole.ADMIN)) {
    return <CoachPageLoading label="Loading coach settings..." />;
  }

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault();
    setSavedNotice('Coach preferences updated for this session.');
    setTimeout(() => setSavedNotice(null), 3500);
  };

  return (
    <CoachPageLayout
      section="Settings"
      title="Coaching Preferences"
      description="Review your coaching profile and adjust engagement thresholds for this session."
      sampleLabel="Preview settings · not persisted"
      maxWidth="narrow"
    >

      {savedNotice && (
        <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-semibold text-emerald-900 shadow-sm animate-in fade-in">
          ✓ {savedNotice}
        </div>
      )}

      <form onSubmit={handleSave} className="flex flex-col gap-6">
        {/* Coach Profile */}
        <div className="rounded-2xl border border-[#e8d7c6] bg-white p-5 shadow-sm dark:border-[#38271e] dark:bg-[#1a1410]">
          <h2 className="text-sm font-bold text-[#1d140d] dark:text-white mb-4">
            🧭 Coach Profile
          </h2>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-bold text-[#4e4035] dark:text-[#c4b5a5] mb-1">
                Coach Name
              </label>
              <input
                type="text"
                disabled
                value={userIdentity.displayName || 'Sarah Chen'}
                className="w-full rounded-xl border border-[#d8c4b3] bg-[#fbf8f5] px-3.5 py-2 text-xs font-semibold text-[#8a7667] dark:border-[#4a3528] dark:bg-[#15100c]"
              />
            </div>
            <div>
              <label className="block text-xs font-bold text-[#4e4035] dark:text-[#c4b5a5] mb-1">
                Coaching Certification
              </label>
              <input
                type="text"
                value={certification}
                onChange={(e) => setCertification(e.target.value)}
                className="w-full rounded-xl border border-[#d8c4b3] bg-white px-3.5 py-2 text-xs font-medium text-[#1d140d] focus:border-[#1d140d] focus:outline-none dark:border-[#4a3528] dark:bg-[#120d09] dark:text-white"
              />
            </div>
            <div>
              <label className="block text-xs font-bold text-[#4e4035] dark:text-[#c4b5a5] mb-1">
                Coaching Organization
              </label>
              <input
                type="text"
                value={organizationName}
                onChange={(e) => setOrganizationName(e.target.value)}
                className="w-full rounded-xl border border-[#d8c4b3] bg-white px-3.5 py-2 text-xs font-medium text-[#1d140d] focus:border-[#1d140d] focus:outline-none dark:border-[#4a3528] dark:bg-[#120d09] dark:text-white"
              />
            </div>
            <div>
              <label className="block text-xs font-bold text-[#4e4035] dark:text-[#c4b5a5] mb-1">
                Coaching Specialty
              </label>
              <input
                type="text"
                value={specialty}
                onChange={(e) => setSpecialty(e.target.value)}
                className="w-full rounded-xl border border-[#d8c4b3] bg-white px-3.5 py-2 text-xs font-medium text-[#1d140d] focus:border-[#1d140d] focus:outline-none dark:border-[#4a3528] dark:bg-[#120d09] dark:text-white"
              />
            </div>
          </div>
        </div>

        {/* Engagement Thresholds */}
        <div className="rounded-2xl border border-[#e8d7c6] bg-white p-5 shadow-sm dark:border-[#38271e] dark:bg-[#1a1410]">
          <h2 className="text-sm font-bold text-[#1d140d] dark:text-white mb-4">
            ⚠️ Engagement &amp; Reminder Thresholds
          </h2>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-bold text-[#4e4035] dark:text-[#c4b5a5] mb-1">
                Follow-up threshold (%): {adherenceThreshold}%
              </label>
              <input
                type="range"
                min={50}
                max={85}
                value={adherenceThreshold}
                onChange={(e) => setAdherenceThreshold(Number(e.target.value))}
                className="w-full accent-[#1d140d]"
              />
              <p className="text-[11px] text-[#9e8a7b] mt-1">
                Flag a client for follow-up when 7-day adherence drops below {adherenceThreshold}%.
              </p>
            </div>

            <div>
              <label className="block text-xs font-bold text-[#4e4035] dark:text-[#c4b5a5] mb-1">
                Missed Meal Reminder: {missedLogsThreshold} days
              </label>
              <input
                type="range"
                min={1}
                max={4}
                value={missedLogsThreshold}
                onChange={(e) => setMissedLogsThreshold(Number(e.target.value))}
                className="w-full accent-[#1d140d]"
              />
              <p className="text-[11px] text-[#9e8a7b] mt-1">
                Show a reminder after {missedLogsThreshold} days without a meal entry.
              </p>
            </div>
          </div>

          <div className="mt-4 pt-4 border-t border-[#e8d7c6]/60 dark:border-[#38271e] flex items-center justify-between">
            <div>
              <p className="text-xs font-bold text-[#1d140d] dark:text-white">Accepting New Clients</p>
              <p className="text-[11px] text-[#7a6858]">Allow new members to request coaching support</p>
            </div>
            <button
              type="button"
              onClick={() => setAcceptingClients(!acceptingClients)}
              className={`rounded-full px-3 py-1 text-xs font-bold transition ${
                acceptingClients
                  ? 'bg-emerald-100 text-emerald-800'
                  : 'bg-[#f5ebe0] text-[#7a6858]'
              }`}
            >
              {acceptingClients ? '✓ Accepting' : 'Paused'}
            </button>
          </div>
        </div>

        {/* Save CTA */}
        <div className="flex justify-end">
          <button
            type="submit"
            className="rounded-xl bg-[#1d140d] px-6 py-2.5 text-xs font-bold text-white shadow-sm hover:bg-[#342417] transition dark:bg-[#f3c99f] dark:text-[#1d140d]"
          >
            Save preferences
          </button>
        </div>
      </form>
    </CoachPageLayout>
  );
}
