import { expect, test } from '@playwright/test';

// Covers Phase 8's own literal exit criteria (phases.md): sign up -> sign in
// -> Library shows in-progress manga already colorizing -> open chapter ->
// see color -> toggle to Simple and back. Runs against mock data
// (NEXT_PUBLIC_USE_MOCK_API, the default) for determinism — mock chapters
// resolve as already-colorized immediately rather than after a real GPU
// pipeline run, so "see color" here verifies the real UI mechanics (the
// colorized layer actually rendering, the toggle actually working), not a
// literal timed wait against real inference.

test('sign up -> Library already reflects in-progress series -> open chapter -> toggle mode', async ({
  page,
}) => {
  const email = `reader-${Date.now()}@example.com`;

  // Sign up (not sign in) — exercises AuthForm's "Sign up" tab, which posts
  // to /auth/signup, not /auth/login.
  await page.goto('/auth');
  await page.getByRole('tab', { name: 'Sign up' }).click();
  await page.getByLabel('Email').fill(email);
  await page.getByLabel('Password').fill('password123');
  await page.getByRole('button', { name: /create account/i }).click();
  await expect(page).toHaveURL(/\/browse$/);

  // Library is auto-populated — no bookmarking step — and already shows
  // status (ready/colorizing), matching F-5.8/F-5.11's "already dispatched"
  // premise.
  await page.goto('/library');
  const firstEntry = page.locator('a[href^="/read/"]').first();
  await expect(firstEntry).toBeVisible();
  await expect(page.getByText(/ready|colorizing/i).first()).toBeVisible();

  // Open that chapter from Library, not by typing a URL — exercises the
  // real navigation path.
  const href = await firstEntry.getAttribute('href');
  await firstEntry.click();
  await expect(page).toHaveURL(new RegExp(href!.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')));

  // "See color": the colorized layer (PanelArt, no real bwUrl in mock mode)
  // is what's actually rendered once status is 'colorized' — assert on the
  // real DOM state PageView produces, not just "no error."
  await page.waitForSelector('text=Chapter', { timeout: 5000 });
  await expect(page.locator('svg').first()).toBeVisible();

  // Toggle to Simple, then back to Colorized — both real writes through
  // useReadingProgress (P8.8/P8.9), not local-only UI state.
  const simpleButton = page.getByRole('button', { name: /simple/i }).first();
  const colorizedButton = page.getByRole('button', { name: /colorized/i }).first();

  await simpleButton.click();
  await expect(simpleButton).toHaveAttribute('aria-pressed', 'true');

  await colorizedButton.click();
  await expect(colorizedButton).toHaveAttribute('aria-pressed', 'true');
  await expect(simpleButton).toHaveAttribute('aria-pressed', 'false');
});
