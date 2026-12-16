import type { ReactNode } from 'react';

interface CoachPageLayoutProps {
  section: string;
  title: string;
  description: string;
  actions?: ReactNode;
  sampleLabel?: string;
  maxWidth?: 'wide' | 'narrow';
  children?: ReactNode;
}

export function CoachPageLayout({
  section,
  title,
  description,
  actions,
  sampleLabel,
  maxWidth = 'wide',
  children
}: CoachPageLayoutProps) {
  const widthClass = maxWidth === 'narrow' ? 'max-w-4xl' : 'max-w-7xl';

  return (
    <div className={`mx-auto flex w-full ${widthClass} flex-col gap-6 px-4 py-6 sm:px-6 lg:px-8 xl:px-10 2xl:px-12`}>
      <header className="flex flex-col gap-4 border-b border-[#ead9ca] pb-6 sm:flex-row sm:items-end sm:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <p className="text-xs font-bold uppercase tracking-[0.16em] text-[#7a4b28]">
              Coach Workspace <span className="px-1 text-[#b59b84]">/</span> {section}
            </p>
            {sampleLabel ? (
              <span className="rounded-full border border-[#d8c4b3] bg-[#fffaf5] px-2.5 py-1 text-[10px] font-semibold normal-case tracking-normal text-[#7a4b28]">
                {sampleLabel}
              </span>
            ) : null}
          </div>
          <h1 className="mt-2 text-2xl font-bold tracking-tight text-[#1d140d] dark:text-[#fbf9f7] sm:text-3xl">
            {title}
          </h1>
          <p className="mt-1.5 max-w-3xl text-sm leading-6 text-[#5f5145] dark:text-[#c4b5a8]">
            {description}
          </p>
        </div>
        {actions ? <div className="flex shrink-0 flex-wrap items-center gap-2">{actions}</div> : null}
      </header>
      {children}
    </div>
  );
}

export function CoachPageLoading({ label }: { label: string }) {
  return (
    <div role="status" aria-live="polite" className="flex min-h-[40vh] items-center justify-center p-6 text-[#5f5145]">
      <div className="flex flex-col items-center gap-3">
        <div className="h-8 w-8 animate-spin rounded-full border-2 border-[#7a4b28] border-t-transparent" />
        <p className="text-sm font-medium">{label}</p>
      </div>
    </div>
  );
}
