'use client';

import { useRouter, useSearchParams } from 'next/navigation';
import { Suspense, useEffect } from 'react';

import { Header } from '@/components/layout/Header';
import { Spinner } from '@/components/ui';
import { useAuthStore } from '@/store/useAuthStore';

/**
 * Google OAuth redirect target (`/auth/callback`) — where the backend's
 * `GET /auth/google/callback` (real mode) hands off after minting a token.
 * `token`/`id`/`email`/`name`/`avatar_url` arrive as query params (there's
 * no shared cookie domain between the frontend :3000 and backend :8000 in
 * dev to hand a session off any other way); this page builds the
 * `AuthSession`, stores it via `useAuthStore` (same store/cookie-mirror path
 * every other sign-in writes through), then lands on `/browse` — the same
 * destination the old mock sign-in flow used.
 */
function AuthCallbackContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const setSession = useAuthStore((state) => state.setSession);

  useEffect(() => {
    const token = searchParams.get('token');
    const id = searchParams.get('id');
    const email = searchParams.get('email');
    if (!token || !id || !email) {
      router.replace('/auth');
      return;
    }
    setSession({
      token,
      user: {
        id,
        email,
        name: searchParams.get('name') || null,
        avatarUrl: searchParams.get('avatar_url') || null,
      },
    });
    router.replace('/browse');
    // eslint-disable-next-line react-hooks/exhaustive-deps -- runs once on mount against the redirect's own query params
  }, []);

  return (
    <>
      <Header variant="minimal" />
      <main className="flex min-h-[calc(100dvh-4rem)] items-center justify-center px-4">
        <div className="flex flex-col items-center gap-4">
          <Spinner size="lg" />
          <p className="font-mono text-[0.8rem] uppercase tracking-[0.08em] text-ink-mute">
            Signing you in…
          </p>
        </div>
      </main>
    </>
  );
}

export default function AuthCallbackPage() {
  return (
    <Suspense>
      <AuthCallbackContent />
    </Suspense>
  );
}
