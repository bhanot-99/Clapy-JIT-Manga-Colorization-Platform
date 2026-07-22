import { expect, test } from '@playwright/test';

// Covers Phase 7's own stated exit criteria (phases.md): the landing page
// pitches the product, and unauthenticated visitors are routed to sign-in
// before reaching any authenticated route.

test('landing page pitches the product', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { name: /color arrives in a blink/i })).toBeVisible();
});

test('unauthenticated visitor hitting a protected route is redirected to /auth', async ({
  page,
}) => {
  await page.goto('/browse');
  await expect(page).toHaveURL(/\/auth$/);
});

test('sign-in redirects to /browse and the catalog renders', async ({ page }) => {
  await page.goto('/auth');
  await page.getByLabel('Email').fill('reader@example.com');
  await page.getByLabel('Password').fill('password123');
  await page.getByRole('button', { name: /sign in/i }).click();

  await expect(page).toHaveURL(/\/browse$/);
  await expect(page.getByRole('heading', { name: 'Browse' })).toBeVisible();
});
