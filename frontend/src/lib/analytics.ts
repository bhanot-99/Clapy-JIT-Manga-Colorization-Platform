import posthog from 'posthog-js';

/**
 * Privacy-friendly product analytics (PostHog, P10.12/phases.md). Entirely
 * opt-in via env var — with no `NEXT_PUBLIC_POSTHOG_KEY` set (the default:
 * local dev, and any deployment that hasn't configured a free PostHog
 * project), every function here is a real no-op, not a silently-broken
 * call. No account/API key is something this codebase can provision for
 * itself — see docs/RUNBOOK.md's analytics section for the one-time setup.
 *
 * Deliberately conservative defaults for "privacy-friendly": autocapture
 * and session recording are both off (PostHog's defaults for both are ON)
 * — only the explicit events this app calls via `trackEvent` are ever
 * sent, plus one manual pageview call per route change (the App Router
 * doesn't fire full page loads, so PostHog's own automatic pageview
 * capture never fires without this).
 */

let initialized = false;

export function initAnalytics(): void {
  const key = process.env.NEXT_PUBLIC_POSTHOG_KEY;
  if (!key || initialized) return;

  posthog.init(key, {
    api_host: process.env.NEXT_PUBLIC_POSTHOG_HOST ?? 'https://us.i.posthog.com',
    autocapture: false,
    capture_pageview: false,
    capture_pageleave: true,
    disable_session_recording: true,
    respect_dnt: true,
    persistence: 'localStorage',
  });
  initialized = true;
}

export function trackPageview(path: string): void {
  if (!initialized) return;
  posthog.capture('$pageview', { $current_url: path });
}

export function trackEvent(name: string, properties?: Record<string, unknown>): void {
  if (!initialized) return;
  posthog.capture(name, properties);
}

/** Called once on sign-in (JWT `sub`) so events group by user, not just by anonymous device id. */
export function identifyUser(userId: string): void {
  if (!initialized) return;
  posthog.identify(userId);
}

export function resetAnalyticsIdentity(): void {
  if (!initialized) return;
  posthog.reset();
}
