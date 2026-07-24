import * as Sentry from '@sentry/nextjs';

/**
 * Client-side Sentry init (P10.13) — Next.js loads this automatically
 * before any client code runs (the modern replacement for a standalone
 * `sentry.client.config.ts`). Real no-op with no DSN set — see
 * `src/instrumentation.ts`'s docstring and `.env.example`.
 */
const dsn = process.env.NEXT_PUBLIC_SENTRY_DSN;

if (dsn) {
  Sentry.init({
    dsn,
    tracesSampleRate: 0.1,
    // Session Replay is off by default (privacy — same "conservative
    // defaults" call as lib/analytics.ts's PostHog config); enable
    // explicitly later if session replay is ever actually wanted.
    replaysSessionSampleRate: 0,
    replaysOnErrorSampleRate: 0,
  });
}

// Required by the SDK to capture App Router client-side navigations as
// transactions (harmless to export unconditionally — it's a no-op until
// Sentry.init has actually run above).
export const onRouterTransitionStart = Sentry.captureRouterTransitionStart;
