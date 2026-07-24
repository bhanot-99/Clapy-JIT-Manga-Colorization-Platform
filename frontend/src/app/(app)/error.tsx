'use client';

import * as Sentry from '@sentry/nextjs';
import Link from 'next/link';
import { useEffect } from 'react';

import { Button, Card } from '@/components/ui';

/**
 * Route-level error boundary for every authenticated route (P8.14) — Next.js
 * App Router convention: catches a render/fetch throw anywhere under
 * `(app)/` (Browse, Library, Reader, Profile) without taking down the rest
 * of the app shell (Header/Ticker stay mounted, since this only replaces
 * `{children}` inside `(app)/layout.tsx`, not the layout itself).
 */
export default function AppError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error(error);
    Sentry.captureException(error);
  }, [error]);

  return (
    <Card elevated className="mx-auto mt-12 max-w-[520px] p-8 text-center">
      <div className="mb-3 font-mono text-[0.72rem] font-bold uppercase tracking-[0.18em] text-ink-mute">
        § Error
      </div>
      <h1 className="mb-3 font-display text-[1.6rem] font-black uppercase">
        Something <span className="text-volt">broke.</span>
      </h1>
      <p className="mb-6 text-ink-soft">
        {error.message || 'An unexpected error stopped this page from loading.'}
      </p>
      <div className="flex flex-wrap items-center justify-center gap-3">
        <Button onClick={reset}>Try again</Button>
        <Link href="/browse" className="font-mono text-[0.8rem] text-volt">
          ← Back to Browse
        </Link>
      </div>
    </Card>
  );
}
