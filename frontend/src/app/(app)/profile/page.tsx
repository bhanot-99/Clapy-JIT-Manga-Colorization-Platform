'use client';

import { useTheme } from 'next-themes';
import { useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';

import { Button, Toggle } from '@/components/ui';
import { useAuthStore } from '@/store/useAuthStore';

const READING_MODE_OPTIONS = [
  { value: 'auto' as const, label: 'Colorized' },
  { value: 'bw' as const, label: 'Simple' },
];

function ProfileRow({
  label,
  value,
  action,
}: {
  label: string;
  value: React.ReactNode;
  action: React.ReactNode;
}) {
  return (
    <div className="mb-4 flex flex-wrap items-center justify-between gap-4 border-brut border-ink bg-paper p-5 shadow-brut">
      <div>
        <div className="font-mono text-[0.7rem] uppercase tracking-[0.08em] text-ink-mute">
          {label}
        </div>
        <div className="mt-1 font-display text-[1.1rem] font-extrabold">{value}</div>
      </div>
      {action}
    </div>
  );
}

/**
 * Profile (`/profile`) — design.md v4 §8.5. Default reading mode is real
 * (P8.13, F-5.10): persisted in `useAuthStore` (no `users` table to store
 * a real per-account default in — same constraint `/auth/login` already
 * lives with) and applied by `ReaderView` whenever a manga has no
 * `reading_status` row of its own yet. "Panels colorized" stays a UI-only
 * mock (no per-user analytics endpoint exists); sign-out and the theme
 * switch are both real, since without sign-out there'd be no way to leave
 * a signed-in session.
 */
export default function ProfilePage() {
  const router = useRouter();
  const session = useAuthStore((state) => state.session);
  const clearSession = useAuthStore((state) => state.clearSession);
  const defaultMode = useAuthStore((state) => state.defaultColorizationMode);
  const setDefaultMode = useAuthStore((state) => state.setDefaultColorizationMode);
  const { resolvedTheme, setTheme } = useTheme();
  const [mounted, setMounted] = useState(false);

  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => setMounted(true), []);

  function handleSignOut() {
    clearSession();
    router.push('/');
  }

  const isDark = mounted && resolvedTheme === 'dark';

  return (
    <div className="max-w-[640px]">
      <div className="mb-3.5 font-mono text-[0.72rem] font-bold uppercase tracking-[0.18em]">
        § Profile · /profile
      </div>
      <h1 className="mb-[30px] font-display text-display-lg font-black uppercase">
        Your <span className="text-volt">account.</span>
      </h1>

      <ProfileRow
        label="Signed in as"
        value={session?.user.email}
        action={
          <Button size="sm" variant="ghost" onClick={handleSignOut}>
            Sign out
          </Button>
        }
      />

      <ProfileRow
        label="Default reading mode"
        value="New series inherit this"
        action={
          <Toggle
            aria-label="Default reading mode"
            options={READING_MODE_OPTIONS}
            value={defaultMode}
            onChange={setDefaultMode}
          />
        }
      />

      <ProfileRow
        label="Theme"
        value={mounted ? (isDark ? 'Dark (night)' : 'Light (bone)') : '—'}
        action={
          <Button size="sm" variant="ghost" onClick={() => setTheme(isDark ? 'light' : 'dark')}>
            Switch
          </Button>
        }
      />

      <ProfileRow
        label="Panels colorized"
        value={<span className="text-volt">8,340</span>}
        action={
          <span className="inline-flex items-center gap-[5px] border-2 border-ink bg-cyan px-[7px] py-[3px] font-mono text-[0.6rem] font-bold uppercase tracking-[0.08em] text-[#052a2d]">
            <span className="h-[6px] w-[6px] rounded-full bg-current" aria-hidden />
            Engine healthy
          </span>
        }
      />
    </div>
  );
}
