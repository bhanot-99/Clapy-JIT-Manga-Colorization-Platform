import { NextResponse } from 'next/server';
import type { NextRequest } from 'next/server';

const SESSION_COOKIE_NAME = 'clapy_session';

/**
 * Protected-route gate (F-5.9 / phases.md 7.11). Every route matched below
 * requires a signed-in session; unauthenticated visitors are redirected to
 * `/auth`. Reads the cookie `useAuthStore` mirrors on sign-in (see
 * lib/session-cookie.ts) — middleware runs on the edge and can't read
 * localStorage, which is where the actual session otherwise lives.
 */
export function middleware(request: NextRequest): NextResponse {
  const hasSession = Boolean(request.cookies.get(SESSION_COOKIE_NAME)?.value);

  if (!hasSession) {
    return NextResponse.redirect(new URL('/auth', request.url));
  }
  return NextResponse.next();
}

export const config = {
  matcher: ['/browse/:path*', '/library/:path*', '/profile/:path*', '/read/:path*'],
};
