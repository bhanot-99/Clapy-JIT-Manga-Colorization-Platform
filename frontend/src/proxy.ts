import { NextResponse } from 'next/server';
import type { NextRequest } from 'next/server';

const SESSION_COOKIE_NAME = 'clapy_session';

/**
 * Protected-route gate (F-5.9 / phases.md 7.11). Every route matched below
 * requires a signed-in session; unauthenticated visitors are redirected to
 * `/auth`. Reads the cookie `useAuthStore` mirrors on sign-in (see
 * lib/session-cookie.ts) — proxy runs on the edge and can't read
 * localStorage, which is where the actual session otherwise lives.
 *
 * `/browse` (incl. manga detail pages) is deliberately NOT gated here as of
 * Phase 9 — F-5.6's exit criterion is a public catalog guests can preview.
 * Reading (`/read/...`) and the account-only pages (`/library`, `/profile`)
 * still require a real Google sign-in.
 *
 * Renamed from `middleware.ts`/`middleware()` per Next.js 16's convention
 * rename (https://nextjs.org/docs/messages/middleware-to-proxy) — same
 * runtime behavior, file/export name only.
 */
export function proxy(request: NextRequest): NextResponse {
  const hasSession = Boolean(request.cookies.get(SESSION_COOKIE_NAME)?.value);

  if (!hasSession) {
    return NextResponse.redirect(new URL('/auth', request.url));
  }
  return NextResponse.next();
}

export const config = {
  matcher: ['/library/:path*', '/profile/:path*', '/read/:path*'],
};
