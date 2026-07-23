import { expect, test } from '@playwright/test';

// Covers Phase 7's own stated exit criteria (phases.md): the landing page
// pitches the product, and unauthenticated visitors are routed to sign-in
// before reaching any authenticated route. Updated for Phase 9: Browse is
// now public (F-5.6's exit criterion) — reading is the route that's gated.

test('landing page pitches the product', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: /ink goes in/i })).toBeVisible();
});

test('guest can preview Browse but reading a chapter redirects to /auth', async ({ page }) => {
  await page.goto('/browse');
  await expect(page).toHaveURL(/\/browse$/);
  await expect(page.getByRole('heading', { name: /catalog/i })).toBeVisible();

  await page.goto('/read/mock-neon-shadows/1');
  await expect(page).toHaveURL(/\/auth$/);
});

test('continue as guest lands on Browse with no session', async ({ page }) => {
  await page.goto('/auth');
  await page.getByRole('button', { name: /continue as guest/i }).click();
  await expect(page).toHaveURL(/\/browse$/);
  await expect(page.getByRole('link', { name: 'Library' })).not.toBeVisible();
});

test('sign-in with Google redirects to /browse and Library becomes visible', async ({ page }) => {
  await page.goto('/auth');
  await page.getByRole('button', { name: /continue with google/i }).click();

  await expect(page).toHaveURL(/\/browse$/);
  await expect(page.getByRole('heading', { name: /catalog/i })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Library' })).toBeVisible();
});
