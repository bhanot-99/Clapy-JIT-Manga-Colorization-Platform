'use client';

import { Moon, Sun } from 'lucide-react';
import { useTheme } from 'next-themes';
import { useEffect, useState } from 'react';

/** Dark/light toggle — design.md §5.4/§9, next-themes-backed (7.18 wires this up app-wide). */
export function ThemeToggle() {
  const { resolvedTheme, setTheme } = useTheme();
  // next-themes can't know the resolved theme until after hydration; render nothing until then
  // to avoid a server/client mismatch flash.
  const [mounted, setMounted] = useState(false);
  // Deliberate one-time client-only render to bridge server/client hydration
  // divergence; can't be a lazy useState initializer since this must stay false during SSR.
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => setMounted(true), []);

  if (!mounted) return <div className="h-9 w-9" aria-hidden />;

  const isDark = resolvedTheme === 'dark';

  return (
    <button
      onClick={() => setTheme(isDark ? 'light' : 'dark')}
      aria-label={isDark ? 'Switch to light theme' : 'Switch to dark theme'}
      className="flex h-9 w-9 items-center justify-center rounded-md text-ink-700 transition-colors duration-motion-fast hover:bg-accent-soft hover:text-ink-900"
    >
      {isDark ? <Sun size={18} /> : <Moon size={18} />}
    </button>
  );
}
