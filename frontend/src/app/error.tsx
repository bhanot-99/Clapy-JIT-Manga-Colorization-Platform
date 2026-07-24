'use client';

import * as Sentry from '@sentry/nextjs';
import Link from 'next/link';
import { useEffect } from 'react';

import { Button, Card } from '@/components/ui';

/**
 * Root-segment error boundary (P8.14) — catches a render/fetch throw on
 * any public route (Landing, Auth) not already covered by `(app)/error.tsx`.
 * Renders inside the existing root `layout.tsx` (html/body stay intact);
 * only a true root-layout crash would need `global-error.tsx`, which
 * nothing in this app's layout does (no data fetching there) — not built
 * speculatively.
 */
export default function RootError({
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
    <div className="flex min-h-dvh items-center justify-center px-4">
      <Card elevated className="w-full max-w-[520px] p-8 text-center">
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
          <Link href="/" className="font-mono text-[0.8rem] text-volt">
            ← Back home
          </Link>
        </div>
      </Card>
    </div>
  );
}
