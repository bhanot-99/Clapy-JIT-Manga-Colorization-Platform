/**
 * Mirrors the auth token into a plain (non-httpOnly) cookie, purely so
 * `middleware.ts` — which runs on the edge and cannot read localStorage —
 * can check "is someone signed in" for route protection (F-5.9). The
 * session itself still lives in `useAuthStore` (localStorage via zustand
 * persist); this cookie is a presence-check mirror, not a second source of
 * truth. It can't be httpOnly because there's no real backend issuing a
 * `Set-Cookie` response yet (auth is mocked client-side) — revisit once a
 * real `/auth/login` endpoint exists.
 */
const SESSION_COOKIE_NAME = 'clapy_session';
const MAX_AGE_SECONDS = 60 * 60 * 24 * 7;

export function setSessionCookie(token: string): void {
  const secure = window.location.protocol === 'https:' ? '; Secure' : '';
  document.cookie = `${SESSION_COOKIE_NAME}=${encodeURIComponent(token)}; path=/; max-age=${MAX_AGE_SECONDS}; SameSite=Lax${secure}`;
}

export function clearSessionCookie(): void {
  document.cookie = `${SESSION_COOKIE_NAME}=; path=/; max-age=0`;
}
