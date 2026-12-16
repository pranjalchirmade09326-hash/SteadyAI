'use client';

import { useAuth } from '@/auth';
import { usePlatformContext } from '@/features/platform/PlatformProvider';
import { usePathname } from 'next/navigation';

const ROUTE_METAS: Record<string, { title: string; icon: string }> = {
  '/admin/agentops': { title: 'AI Agent Operations', icon: '🧠' },
  '/admin': { title: 'Platform Operations', icon: '🛡️' },
  '/onboarding/diet': { title: 'Nutrition Preferences', icon: '🥗' },
  '/onboarding/experience': { title: 'Activity Experience', icon: '🏃' },
  '/onboarding/goal': { title: 'Wellness Goals', icon: '🎯' },
  '/onboarding/time': { title: 'Schedule & Availability', icon: '🗓️' },
  '/onboarding': { title: 'Your Wellness Setup', icon: '✨' },
  '/coach/dashboard': { title: 'Coach Workspace', icon: '🧭' },
  '/coach/members': { title: 'Coach Workspace', icon: '🧭' },
  '/coach/community': { title: 'Coach Workspace', icon: '🧭' },
  '/coach/nutrition': { title: 'Coach Workspace', icon: '🧭' },
  '/coach/reports': { title: 'Coach Workspace', icon: '🧭' },
  '/coach/settings': { title: 'Coach Workspace', icon: '🧭' },
  '/coach/workouts': { title: 'Coach Workspace', icon: '🧭' },
  '/app': { title: 'Member Dashboard', icon: '🏃' },
  '/dashboard': { title: 'Member Dashboard', icon: '🏃' },
  '/agents': { title: 'AI Agent Library', icon: '🧠' },
  '/nutrition': { title: 'Nutrition & Vision Log', icon: '🥗' },
  '/workouts': { title: 'Workout Routines', icon: '🏋️' },
  '/ai-coach': { title: '24/7 AI Health Copilot', icon: '🤖' },
  '/reports': { title: 'Health Synthesis Reports', icon: '📊' },
  '/challenges': { title: 'Community Challenges', icon: '🏆' },
  '/community': { title: 'Community Discussions', icon: '👥' },
  '/check-in': { title: 'Daily Check-in', icon: '✅' },
  '/coaching': { title: 'Coaching', icon: '🩺' },
  '/store': { title: 'Wellness Store', icon: '🛍️' },
  '/coach': { title: 'Coach Workspace', icon: '🧭' },
  '/settings': { title: 'Settings & Integrations', icon: '⚙️' }
};

export function PlatformTopHeader() {
  const pathname = usePathname();
  const { workspace, userIdentity } = usePlatformContext();
  const { isDemo } = useAuth();

  const customStoredName = typeof window !== 'undefined' ? window.localStorage.getItem('steadyai.user.name') : null;
  const displayName = customStoredName || userIdentity.displayName || 'Member';
  const roleName = workspace.role === 'ADMIN' ? 'Admin' : workspace.role === 'COACH' ? 'Coach' : 'Member';

  const currentKey = Object.keys(ROUTE_METAS).find(k => pathname === k || pathname.startsWith(`${k}/`));
  const currentMeta = currentKey ? ROUTE_METAS[currentKey] : { title: 'Workspace', icon: '⚡' };

  return (
    <header className="hidden md:flex sticky top-0 z-30 w-full items-center justify-between border-b border-[#ead9ca] bg-[#fffaf5]/90 px-6 py-2.5 backdrop-blur-md">
      {/* Left: Breadcrumb / Section Header */}
      <div className="flex items-center gap-2.5">
        <span className="text-lg">{currentMeta.icon}</span>
        <h2 className="text-sm font-bold text-[#1d140d] tracking-tight">
          {currentMeta.title}
        </h2>
        <span className="rounded-full bg-[#f3e7da] px-2.5 py-0.5 text-[10px] font-bold text-[#7a4b28] uppercase tracking-wider">
          {roleName}
        </span>
      </div>

      <div className="flex items-center gap-2">
        {isDemo ? (
          <span className="rounded-full border border-[#d8c4b3] bg-[#fffaf5] px-2.5 py-1 text-[10px] font-bold uppercase tracking-wide text-[#7a4b28]">
            Demo data
          </span>
        ) : null}
        <div className="flex items-center gap-2 rounded-full border border-[#ead9ca] bg-white py-1 px-3 shadow-xs">
          <span className="h-2 w-2 rounded-full bg-emerald-500 animate-pulse" />
          <span className="text-xs font-semibold text-[#1d140d]">
            {displayName}
          </span>
        </div>
      </div>
    </header>
  );
}
