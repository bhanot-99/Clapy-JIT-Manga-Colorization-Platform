'use client';

import { useEffect, useState } from 'react';

/** React hook wrapper around the `prefers-reduced-motion` media query, live-updating. */
export function usePrefersReducedMotion(): boolean {
  const [reduced, setReduced] = useState(false);

  useEffect(() => {
    const query = window.matchMedia('(prefers-reduced-motion: reduce)');
    // Reads a browser-only API (matchMedia) that doesn't exist during SSR, so it can't
    // be a lazy useState initializer; this is the initial client-side sync, not a
    // cascading update.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setReduced(query.matches);

    const handleChange = (event: MediaQueryListEvent) => setReduced(event.matches);
    query.addEventListener('change', handleChange);
    return () => query.removeEventListener('change', handleChange);
  }, []);

  return reduced;
}
