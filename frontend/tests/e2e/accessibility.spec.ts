import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';

// Phase 10 P10.14 — WCAG 2.1 A/AA automated audit via axe-core, run against
// the real running app (not a static snapshot). Covers every route reachable
// without a real Google OAuth round-trip: guests can preview the landing
// page, Browse, a manga detail page, the sign-in screen, and the docs site.
// `/library`/`/profile`/`/read/...` are gated behind a real session and are
// out of this audit's reach in CI the same way they're out of e2e's reach
// elsewhere in this repo (see landing.spec.ts's own guest-only coverage).

const ROUTES = [
  '/',
  '/browse',
  '/auth',
  '/docs',
  '/docs/getting-started',
  '/docs/write-up',
] as const;

for (const route of ROUTES) {
  test(`${route} has no automatically-detectable WCAG 2.1 A/AA violations`, async ({ page }) => {
    await page.goto(route);
    const results = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
      .analyze();

    expect(
      results.violations,
      JSON.stringify(results.violations, null, 2),
    ).toEqual([]);
  });
}

test('a real manga detail page has no automatically-detectable WCAG 2.1 A/AA violations', async ({
  page,
}) => {
  // Navigates through Browse rather than hardcoding a MangaDex id, same
  // reasoning as scripts/load_test.py's own title resolution -- the
  // catalog is live, not fixed, so this stays valid as it changes.
  await page.goto('/browse');
  await page.getByRole('link').first().click();
  await page.waitForLoadState('networkidle');

  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .analyze();

  expect(results.violations, JSON.stringify(results.violations, null, 2)).toEqual([]);
});
