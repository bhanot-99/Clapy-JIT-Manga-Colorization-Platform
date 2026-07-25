'use client';

import { useRouter, useSearchParams } from 'next/navigation';
import { useEffect, useState } from 'react';

import { Button, Card } from '@/components/ui';
import { startGoogleSignIn } from '@/lib/api';
import { useAuthStore } from '@/store/useAuthStore';

/** Google's official 4-color "G" glyph — brand guidelines call for the mark as-is, not recolored. */
function GoogleGlyph() {
  return (
    <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden>
      <path
        fill="#4285F4"
        d="M17.64 9.2c0-.64-.06-1.25-.16-1.84H9v3.48h4.84a4.14 4.14 0 0 1-1.8 2.72v2.26h2.9c1.7-1.57 2.7-3.87 2.7-6.62Z"
      />
      <path
        fill="#34A853"
        d="M9 18c2.43 0 4.47-.8 5.96-2.18l-2.9-2.26c-.8.54-1.84.86-3.06.86-2.35 0-4.34-1.59-5.05-3.72H.98v2.33A9 9 0 0 0 9 18Z"
      />
      <path
        fill="#FBBC05"
        d="M3.95 10.7A5.4 5.4 0 0 1 3.66 9c0-.59.1-1.17.29-1.7V4.97H.98A9 9 0 0 0 0 9c0 1.45.35 2.83.98 4.03l2.97-2.33Z"
      />
      <path
        fill="#EA4335"
        d="M9 3.58c1.32 0 2.51.46 3.44 1.35l2.58-2.58C13.46.89 11.43 0 9 0A9 9 0 0 0 .98 4.97l2.97 2.33C4.66 5.17 6.65 3.58 9 3.58Z"
      />
    </svg>
  );
}

/**
 * Sign-in panel (`/auth`) — design.md v4 §7.4/§8.2. Google Sign-In (F-5.12)
 * replaces the old email/password form — real accounts via a `users` table,
 * not a placeholder. "Continue as Guest" is plain navigation to `/browse`
 * (now public, F-5.6's exit criterion) — no session is created; Library/
 * Profile stay hidden and `/read/...` stays gated until a real sign-in.
 */
export function AuthForm() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const expired = searchParams.get('expired') === '1';
  const [loading, setLoading] = useState(false);
  const setSession = useAuthStore((state) => state.setSession);
  const session = useAuthStore((state) => state.session);

  useEffect(() => {
    if (session) router.replace('/browse');
  }, [session, router]);

  async function handleGoogleSignIn() {
    setLoading(true);
    const mockSession = await startGoogleSignIn();
    // Real mode navigates the browser away entirely (see startGoogleSignIn) —
    // only mock mode returns a session here to apply directly.
    if (mockSession) setSession(mockSession);
  }

  return (
    <Card elevated className="mx-auto w-full max-w-[440px]">
      <div className="px-7 pt-[26px]">
        <div className="mb-3.5 inline-flex items-center gap-2 font-mono text-[0.72rem] font-bold uppercase tracking-[0.18em]">
          <span className="h-2 w-2 animate-live rounded-full bg-marker" />
          /auth
        </div>
        <h2 className="font-display text-[1.7rem] font-black uppercase leading-[0.95] tracking-[-0.02em]">
          {expired ? (
            <>
              Session <span className="text-volt">expired.</span>
            </>
          ) : (
            'Sign in to Clapy.'
          )}
        </h2>
        <p className="mt-2 font-mono text-[0.9rem] tracking-[0.02em] text-ink-mute">
          {expired
            ? 'Your sign-in timed out — sign in again to keep reading.'
            : 'First time or coming back — a chapter you open starts dispatching to color right away.'}
        </p>
      </div>

      <div className="flex flex-col gap-3 px-7 pb-7 pt-7">
        <Button
          type="button"
          variant="ink"
          block
          loading={loading}
          onClick={handleGoogleSignIn}
          className="gap-3"
        >
          <GoogleGlyph />
          Continue with Google
        </Button>

        <Button type="button" variant="ghost" block onClick={() => router.push('/browse')}>
          Continue as guest
        </Button>

        <p className="mt-1 text-center font-mono text-[0.68rem] tracking-[0.04em] text-ink-mute">
          Guests can browse, but reading requires a Google account.
        </p>
        <p className="text-center font-mono text-[0.68rem] tracking-[0.04em] text-ink-mute">
          SECURED · NEURAL PALETTE ENGINE
        </p>
      </div>
    </Card>
  );
}
