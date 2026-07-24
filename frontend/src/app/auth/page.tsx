import { Suspense } from 'react';

import { AuthForm } from '@/components/auth/AuthForm';
import { Header } from '@/components/layout/Header';

/** Sign-in / sign-up (`/auth`) — public, unauthenticated. design.md §8.2. Phase 7.10. */
export default function AuthPage() {
  return (
    <>
      <Header variant="minimal" />
      <main className="flex min-h-[calc(100dvh-4rem)] items-center px-4 py-16 sm:px-6 lg:px-8">
        {/* AuthForm reads `?expired=1` via useSearchParams, which requires a
            Suspense boundary at the page level (same convention as
            app/auth/callback/page.tsx) so this page can still statically
            prerender. */}
        <Suspense>
          <AuthForm />
        </Suspense>
      </main>
    </>
  );
}
