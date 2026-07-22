import type { ReactNode } from 'react';

import { Header } from '@/components/layout/Header';

/**
 * App shell (route group, no URL prefix) — design.md §8.3. Wraps every
 * authenticated route (`/browse`, `/library`, `/profile`); `middleware.ts`
 * is what actually enforces the auth gate (P7.11) — this layout just
 * provides the persistent nav (P7.12).
 */
export default function AppLayout({ children }: { children: ReactNode }) {
  return (
    <>
      <Header variant="app" />
      <main className="mx-auto max-w-[1280px] px-4 py-8 sm:px-6 lg:px-8">{children}</main>
    </>
  );
}
