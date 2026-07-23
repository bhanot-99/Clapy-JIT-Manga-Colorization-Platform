import type { ReactNode } from 'react';

import { Header } from '@/components/layout/Header';

/**
 * App shell (route group, no URL prefix) — design.md v4 §8. Wraps every
 * authenticated route (`/browse`, `/library`, `/profile`, `/read/[id]/[chapter]`);
 * `proxy.ts` is what actually enforces the auth gate — this layout just
 * provides the persistent Header + Ticker chrome.
 */
export default function AppLayout({ children }: { children: ReactNode }) {
  return (
    <>
      <Header variant="app" />
      <main className="mx-auto max-w-[1320px] px-4 py-[clamp(30px,5vw,54px)] sm:px-6 lg:px-10">
        {children}
      </main>
    </>
  );
}
