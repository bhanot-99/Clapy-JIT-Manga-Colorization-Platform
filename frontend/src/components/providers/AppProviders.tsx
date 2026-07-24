'use client';

import { QueryClientProvider } from '@tanstack/react-query';
import { ThemeProvider } from 'next-themes';
import { usePathname, useSearchParams } from 'next/navigation';
import { Suspense, useEffect, useState } from 'react';
import type { ReactNode } from 'react';

import { initAnalytics, trackPageview } from '@/lib/analytics';
import { createQueryClient } from '@/lib/query-client';

/** Fires one PostHog pageview per route change — App Router has no full page loads to hook. */
function AnalyticsPageviewTracker() {
  const pathname = usePathname();
  const searchParams = useSearchParams();

  useEffect(() => {
    initAnalytics();
  }, []);

  useEffect(() => {
    const query = searchParams.toString();
    trackPageview(query ? `${pathname}?${query}` : pathname);
  }, [pathname, searchParams]);

  return null;
}

/** Bundles the 7.6/7.18 providers — next-themes (dark default per design.md §2.3) + TanStack Query. */
export function AppProviders({ children }: { children: ReactNode }) {
  const [queryClient] = useState(() => createQueryClient());

  return (
    <ThemeProvider attribute="class" defaultTheme="dark" enableSystem={false}>
      <QueryClientProvider client={queryClient}>
        <Suspense fallback={null}>
          <AnalyticsPageviewTracker />
        </Suspense>
        {children}
      </QueryClientProvider>
    </ThemeProvider>
  );
}
