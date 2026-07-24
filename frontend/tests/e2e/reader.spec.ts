import { createHmac } from 'node:crypto';
import { readFileSync } from 'node:fs';
import path from 'node:path';

import { expect, test } from '@playwright/test';

// Covers Phase 8's own literal exit criteria (phases.md): sign in -> Library
// reflects an in-progress series -> open chapter -> toggle mode.
//
// Rewritten for Phase 10 P10.14 (was broken since Phase 9's mock->real-mode
// flip, NEXT_PUBLIC_USE_MOCK_API=false by default -- "Continue with Google"
// now genuinely navigates to accounts.google.com, which a real Google test
// account is required to complete and this suite has none). Runs against
// the REAL backend/MangaDex instead of mock data, same "no mocking" pattern
// as scripts/load_test.py and scripts/seed_db.py (P10.2/P10.9): mints a
// locally-signed JWT (same secret the real backend verifies against) and
// lands it via `/auth/callback`, the app's own real OAuth-completion route
// -- not a raw localStorage/cookie guess -- so this test exercises the same
// code path a real Google sign-in does after Google's own redirect.

function base64url(input: Buffer | string): string {
  return Buffer.from(input)
    .toString('base64')
    .replace(/\+/g, '-')
    .replace(/\//g, '_')
    .replace(/=+$/, '');
}

function loadJwtSecret(): { secret: string; algorithm: string } {
  const envPath = path.resolve(__dirname, '../../../backend/.env');
  let secret = process.env.JWT_SECRET ?? 'change_me_in_production';
  let algorithm = 'HS256';
  try {
    for (const line of readFileSync(envPath, 'utf-8').split('\n')) {
      if (line.startsWith('JWT_SECRET=')) secret = line.slice('JWT_SECRET='.length).trim();
      if (line.startsWith('JWT_ALGORITHM=')) algorithm = line.slice('JWT_ALGORITHM='.length).trim();
    }
  } catch {
    // backend/.env not found -- fall back to the same default the backend itself uses.
  }
  return { secret, algorithm };
}

/** Mints an HS256 JWT matching src/config/security.py's own sign/verify shape. */
function mintToken(userId: string): string {
  const { secret, algorithm } = loadJwtSecret();
  const now = Math.floor(Date.now() / 1000);
  const header = base64url(JSON.stringify({ alg: algorithm, typ: 'JWT' }));
  const payload = base64url(JSON.stringify({ sub: userId, iat: now, exp: now + 3600 }));
  const signature = base64url(createHmac('sha256', secret).update(`${header}.${payload}`).digest());
  return `${header}.${payload}.${signature}`;
}

test('sign in -> Library reflects an in-progress series -> open chapter -> toggle mode', async ({
  page,
  request,
}) => {
  const backendUrl = 'http://localhost:8000';
  const userId = `e2e-${Date.now()}`;
  const token = mintToken(userId);
  const authHeaders = { Authorization: `Bearer ${token}` };

  // Resolve one real, currently-hosted MangaDex title (same probing
  // approach as load_test.py's `_resolve_shared_titles`) and open its
  // chapter 1 for real -- this is what actually creates the
  // `reading_status` row Library reads.
  const catalog = await request.get(`${backendUrl}/manga`, { params: { limit: 10 } });
  expect(catalog.ok()).toBeTruthy();
  const entries = (await catalog.json()) as { id: string }[];

  let animeId: string | null = null;
  for (const entry of entries) {
    const detail = await request.get(`${backendUrl}/manga/detail/${entry.id}`);
    if (!detail.ok()) continue;
    const { anime_id: candidateId } = (await detail.json()) as { anime_id: string };
    const chapter = await request.get(`${backendUrl}/manga/${candidateId}/chapter/1`, {
      headers: authHeaders,
    });
    if (chapter.ok()) {
      animeId = candidateId;
      break;
    }
  }
  expect(animeId, 'expected at least one real MangaDex title with a working chapter 1').not.toBeNull();

  // Land the session via the app's own real OAuth-completion route, exactly
  // as Google's redirect would -- exercises real code, not a storage guess.
  await page.goto(
    `/auth/callback?token=${token}&id=${userId}&email=e2e%40example.com&name=E2E`,
  );
  await expect(page).toHaveURL(/\/browse$/);

  await page.goto('/library');
  const firstEntry = page.locator('a[href^="/read/"]').first();
  await expect(firstEntry).toBeVisible();

  const href = await firstEntry.getAttribute('href');
  await firstEntry.click();
  await expect(page).toHaveURL(new RegExp(href!.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')));

  // Real B&W page image renders (real GPU inference never completes in this
  // environment -- Open Issue #11 -- so status stays 'colorizing' and the
  // B&W layer is what's actually visible; that's real, expected behavior,
  // not a test gap).
  await expect(page.locator('img').first()).toBeVisible({ timeout: 15000 });

  // Toggle to Simple, then back to Colorized -- real writes through
  // useReadingProgress (P8.8/P8.9), not local-only UI state.
  const simpleButton = page.getByRole('button', { name: /simple/i }).first();
  const colorizedButton = page.getByRole('button', { name: /colorized/i }).first();

  await simpleButton.click();
  await expect(simpleButton).toHaveAttribute('aria-pressed', 'true');

  await colorizedButton.click();
  await expect(colorizedButton).toHaveAttribute('aria-pressed', 'true');
  await expect(simpleButton).toHaveAttribute('aria-pressed', 'false');
});
