'use client';

import { useEffect, useState } from 'react';

/**
 * Real browser online/offline state (P8.17). `navigator.onLine` isn't
 * available during SSR, so this always starts `true` and corrects itself
 * in an effect — a brief false-positive "online" on a genuinely offline
 * first load is preferable to a hydration mismatch.
 */
export function useOnlineStatus(): boolean {
  const [isOnline, setIsOnline] = useState(true);

  useEffect(() => {
    // navigator.onLine is a browser-only API — can't be a lazy useState
    // initializer since this must stay the SSR-safe `true` default during
    // render, same justification as ThemeToggle's matchMedia read.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setIsOnline(navigator.onLine);
    const handleOnline = () => setIsOnline(true);
    const handleOffline = () => setIsOnline(false);
    window.addEventListener('online', handleOnline);
    window.addEventListener('offline', handleOffline);
    return () => {
      window.removeEventListener('online', handleOnline);
      window.removeEventListener('offline', handleOffline);
    };
  }, []);

  return isOnline;
}
