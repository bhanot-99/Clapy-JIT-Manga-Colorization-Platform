#!/usr/bin/env node
/**
 * Lighthouse audit — P8.19's literal deliverable ("Lighthouse: Performance
 * >= 90, Accessibility >= 95"). Launches a real Chrome via chrome-launcher
 * (a lighthouse dependency already installed), signs in through the actual
 * UI via Playwright attached to that same browser over CDP (so cookies +
 * localStorage session are real, not faked), then runs Lighthouse against
 * both a public route and an authenticated one.
 *
 * Usage: node scripts/lighthouse-audit.mjs
 * Requires the app already running at BASE_URL (default localhost:3100) —
 * this script does not start the server itself, matching every other
 * throwaway verification script in this codebase's convention of not
 * managing process lifecycle it doesn't own.
 */
import { chromium } from 'playwright';
import lighthouse from 'lighthouse';
import { launch } from 'chrome-launcher';

const BASE_URL = process.env.LIGHTHOUSE_BASE_URL ?? 'http://localhost:3100';

const chrome = await launch({ chromeFlags: ['--headless=new', '--no-sandbox'] });
const browser = await chromium.connectOverCDP(`http://localhost:${chrome.port}`);

// Sign in for real through the UI so the authenticated audit reflects an
// actual logged-in session (cookie + localStorage), not a faked one.
const context = browser.contexts()[0] ?? (await browser.newContext());
const page = context.pages()[0] ?? (await context.newPage());
await page.goto(`${BASE_URL}/auth`);
await page.getByLabel('Email').fill('lighthouse@example.com');
await page.getByLabel('Password').fill('password123');
await page.getByRole('button', { name: /sign in/i }).click();
await page.waitForURL(`${BASE_URL}/browse`, { timeout: 10_000 });
await page.close();

const config = {
  extends: 'lighthouse:default',
  settings: { onlyCategories: ['performance', 'accessibility'] },
};

const targets = [
  { label: 'Landing (public)', url: `${BASE_URL}/` },
  { label: 'Auth (public)', url: `${BASE_URL}/auth` },
  { label: 'Library (authenticated)', url: `${BASE_URL}/library` },
  { label: 'Reader (authenticated)', url: `${BASE_URL}/read/mock-neon-shadows/1` },
];

let allPassed = true;
for (const target of targets) {
  const result = await lighthouse(target.url, { port: chrome.port }, config);
  const perf = Math.round(result.lhr.categories.performance.score * 100);
  const a11y = Math.round(result.lhr.categories.accessibility.score * 100);
  const perfOk = perf >= 90;
  const a11yOk = a11y >= 95;
  allPassed = allPassed && perfOk && a11yOk;
  console.log(
    `${target.label.padEnd(28)} performance=${perf} (${perfOk ? 'OK' : 'BELOW 90'})  accessibility=${a11y} (${a11yOk ? 'OK' : 'BELOW 95'})`,
  );
}

await browser.close();
await chrome.kill();

if (!allPassed) {
  console.log('\nOne or more pages missed the P8.19 target.');
  process.exitCode = 1;
} else {
  console.log('\nAll audited pages meet P8.19 (Performance >= 90, Accessibility >= 95).');
}
