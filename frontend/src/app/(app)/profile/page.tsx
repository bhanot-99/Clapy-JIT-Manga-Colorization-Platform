'use client';

import { useRouter } from 'next/navigation';

import { Button, Card } from '@/components/ui';
import { useAuthStore } from '@/store/useAuthStore';

/**
 * Profile (`/profile`) — design.md §8.6. The default reading-mode setting
 * is Phase 8 (depends on `reading_status.colorization_mode`); sign-out is
 * built now, both because design.md explicitly lists it here and because
 * without it there'd be no way to leave a signed-in session once P7.11's
 * auth gate exists.
 */
export default function ProfilePage() {
  const router = useRouter();
  const session = useAuthStore((state) => state.session);
  const clearSession = useAuthStore((state) => state.clearSession);

  function handleSignOut() {
    clearSession();
    router.push('/');
  }

  return (
    <div className="max-w-md">
      <h1 className="font-display text-display-lg font-semibold">Profile</h1>
      <Card elevated className="mt-6">
        <p className="text-body-sm text-ink-500">Signed in as</p>
        <p className="font-medium text-ink-900">{session?.user.email}</p>
        <Button variant="secondary" className="mt-6 w-full" onClick={handleSignOut}>
          Sign out
        </Button>
      </Card>
      <p className="mt-4 text-body-sm text-ink-500">
        Default reading-mode setting arrives in Phase 8.
      </p>
    </div>
  );
}
