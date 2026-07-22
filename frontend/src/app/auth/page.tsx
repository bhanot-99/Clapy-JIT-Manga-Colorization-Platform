import { AuthForm } from '@/components/auth/AuthForm';
import { Header } from '@/components/layout/Header';
import { SmoothScrollProvider } from '@/components/providers/SmoothScrollProvider';

/** Sign-in / sign-up (`/auth`) — public, unauthenticated. design.md §8.2. Phase 7.10. */
export default function AuthPage() {
  return (
    <SmoothScrollProvider>
      <Header variant="marketing" />
      <main className="flex min-h-[calc(100vh-4rem)] items-center px-4 py-16 sm:px-6 lg:px-8">
        <AuthForm />
      </main>
    </SmoothScrollProvider>
  );
}
