import * as Sentry from '@sentry/nextjs';

/**
 * Server + edge runtime Sentry init (P10.13) — Next.js's own instrumentation
 * hook (https://nextjs.org/docs/app/building-your-application/optimizing/instrumentation),
 * the modern replacement for a standalone `sentry.server.config.ts`/
 * `sentry.edge.config.ts` pair. A real no-op with no DSN configured (local
 * dev, or any deployment that hasn't set up a free Sentry project yet) —
 * see `.env.example` for the one env var this needs.
 */
export async function register(): Promise<void> {
  const dsn = process.env.SENTRY_DSN ?? process.env.NEXT_PUBLIC_SENTRY_DSN;
  if (!dsn) return;

  if (process.env.NEXT_RUNTIME === 'nodejs') {
    Sentry.init({ dsn, tracesSampleRate: 0.1 });
  }
  if (process.env.NEXT_RUNTIME === 'edge') {
    Sentry.init({ dsn, tracesSampleRate: 0.1 });
  }
}

export const onRequestError = Sentry.captureRequestError;
