'use client';

import { useEffect, useState, useMemo } from 'react';
import { useAuth } from '@/auth';
import { usePlatformContext } from '@/features/platform/PlatformProvider';
import { createApiClient, type PlatformContext, UserRole } from '@/lib/api';
import { getMockPlatformContext } from '@/lib/mockDemoData';
import { ProfileCard } from '@/features/settings/components/ProfileCard';
import { ConnectedServicesCard } from '@/features/settings/components/ConnectedServicesCard';
import { NotificationsCard } from '@/features/settings/components/NotificationsCard';
import { ThemeCard } from '@/features/settings/components/ThemeCard';
import { AdminSystemSettingsCard } from '@/features/settings/components/AdminSystemSettingsCard';
import { AccountSecurityCard } from '@/features/settings/components/AccountSecurityCard';

function SettingsSection({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="space-y-4">
      <h2 className="px-1 text-xs font-bold uppercase tracking-[0.24em] text-[#8a4b22] dark:text-[#f3c99f]">{title}</h2>
      <div className="space-y-4">{children}</div>
    </section>
  );
}

export default function SettingsPage() {
  const { token } = useAuth();
  const { workspace, userIdentity } = usePlatformContext();
  const api = useMemo(() => createApiClient(token ?? undefined), [token]);
  const [context, setContext] = useState<PlatformContext | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let isMounted = true;
    async function fetchContext() {
      try {
        setLoading(true);
        // Connect to backend for real platform context
        const platformContext = await api.getPlatformContext();
        if (isMounted && platformContext) {
          setContext(platformContext);
        }
      } catch {
        // Fallback to active platform context from provider or mock role
        if (isMounted) {
          const fallback = getMockPlatformContext(workspace.role);
          setContext(fallback);
        }
      } finally {
        if (isMounted) {
          setLoading(false);
        }
      }
    }
    fetchContext();
    return () => {
      isMounted = false;
    };
  }, [api, workspace.role]);

  const effectiveContext: PlatformContext = context || {
    userIdentity: {
      id: userIdentity.id || 'usr_member',
      email: userIdentity.email || `${workspace.role.toLowerCase()}@steadyai.local`,
      displayName: userIdentity.displayName || 'Alex Rivera',
      onboardingCompleted: true
    },
    workspace: {
      id: workspace.id || 'ws_steady',
      name: workspace.name || 'Personal Space',
      role: workspace.role
    },
    enabledModules: ['HOME', 'COACHING', 'WORKOUTS', 'NUTRITION', 'REPORTS', 'COMMUNITY', 'STORE', 'SETTINGS']
  };

  if (loading && !context) {
    return <SettingsLoading />;
  }

  return (
    <div className="min-h-screen w-full min-w-0 space-y-6 px-4 pb-28 pt-4 sm:px-6 lg:px-8 xl:px-10 2xl:px-12">
      <header className="rounded-[32px] border border-white/80 bg-[#fffaf5]/[0.84] p-5 shadow-[0_18px_70px_rgba(80,48,24,0.1)] dark:border-[#4a372b] dark:bg-[#231914]/[0.88] dark:shadow-[0_18px_70px_rgba(0,0,0,0.28)] sm:p-7">
        <p className="text-xs font-bold uppercase tracking-[0.26em] text-[#8a4b22] dark:text-[#f3c99f]">Account controls</p>
        <div className="mt-2">
          <h1 className="text-3xl font-bold tracking-[-0.05em] text-[#1d140d] dark:text-[#fff7ed] sm:text-4xl">Settings</h1>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-[#5f5145] dark:text-[#d6c2ae] sm:text-base">
            Keep your account details, wellness preferences, and app experience up to date.
          </p>
        </div>
      </header>

      {/* Admin System Controls - Active for Administrators */}
      {effectiveContext.workspace.role === UserRole.ADMIN ? (
        <SettingsSection title="Administrator & System Controls">
          <AdminSystemSettingsCard />
        </SettingsSection>
      ) : null}

      <div className="grid min-w-0 grid-cols-1 items-start gap-6 xl:grid-cols-[minmax(0,1.15fr)_minmax(20rem,0.85fr)]">
        <div className="min-w-0 space-y-6">
          <SettingsSection title="Profile & Account">
            <ProfileCard />
            <AccountSecurityCard />
          </SettingsSection>
        </div>

        <div className="min-w-0 space-y-6">
          <SettingsSection title="Preferences">
            <NotificationsCard />
            <ThemeCard />
          </SettingsSection>
        </div>
      </div>

      <SettingsSection title="Integrations">
        <ConnectedServicesCard />
      </SettingsSection>
    </div>
  );
}

function SettingsLoading() {
  return (
    <div className="w-full min-h-screen px-4 pb-28 pt-4 sm:px-6 lg:px-8 xl:px-10 2xl:px-12 space-y-6">
      <div className="animate-pulse rounded-[34px] border border-white/80 bg-white/60 p-5">
        <div className="h-4 w-36 rounded-full bg-[#ead9ca]" />
        <div className="mt-4 h-8 w-44 rounded-full bg-[#ead9ca]" />
        <div className="mt-3 h-4 w-2/3 rounded-full bg-[#f3e7da]" />
      </div>
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {[0, 1, 2, 3].map((item) => (
          <div key={item} className="h-56 animate-pulse rounded-[32px] border border-white/80 bg-white/60 p-5">
            <div className="h-4 w-28 rounded-full bg-[#ead9ca]" />
            <div className="mt-4 space-y-3">
              <div className="h-14 rounded-[20px] bg-[#f3e7da]" />
              <div className="h-14 rounded-[20px] bg-[#f3e7da]" />
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
