'use client';

import { useTheme } from 'next-themes';
import { useEffect, useState } from 'react';

import { IconButton } from '@/components/ui';

/** Dark (default) ⇄ Light ("Bone") — design.md v4 §5.4/§9, next-themes-backed. */
export function ThemeToggle() {
  const { resolvedTheme, setTheme } = useTheme();
  // next-themes can't know the resolved theme until after hydration; render nothing until then
  // to avoid a server/client mismatch flash.
  const [mounted, setMounted] = useState(false);
  // Deliberate one-time client-only render to bridge server/client hydration
  // divergence; can't be a lazy useState initializer since this must stay false during SSR.
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => setMounted(true), []);

  if (!mounted) return <div className="h-10 w-10" aria-hidden />;

  const isDark = resolvedTheme === 'dark';

  return (
    <IconButton
      onClick={() => setTheme(isDark ? 'light' : 'dark')}
      aria-label={isDark ? 'Switch to light theme' : 'Switch to dark theme'}
      icon={
        isDark ? (
          // Sun (dark mode active → offer light/"Bone")
          <svg
            width="18"
            height="18"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.2"
          >
            <circle cx="12" cy="12" r="4" />
            <path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5L19 19M19 5l-1.5 1.5M6.5 17.5L5 19" />
          </svg>
        ) : (
          // Moon (light mode active → offer dark)
          <svg
            width="18"
            height="18"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.2"
          >
            <path d="M21 12.8A9 9 0 1111.2 3 7 7 0 0021 12.8z" />
          </svg>
        )
      }
    />
  );
}
