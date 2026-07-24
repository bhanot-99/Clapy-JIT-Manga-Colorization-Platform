import { create } from 'zustand';
import { persist } from 'zustand/middleware';

import { identifyUser, resetAnalyticsIdentity, trackEvent } from '@/lib/analytics';
import { clearSessionCookie, setSessionCookie } from '@/lib/session-cookie';
import type { AuthSession, ColorizationMode } from '@/types/api';

interface AuthState {
  session: AuthSession | null;
  setSession: (session: AuthSession) => void;
  clearSession: () => void;
  /**
   * Applied to a manga the reader has never opened before (P8.13, F-5.10's
   * "account-default" half). There's no `users` table to persist this
   * server-side (the same constraint that shaped `/auth/login`'s
   * no-persistence design) — kept local, persisted to localStorage
   * alongside the session, same as every other client-only preference in
   * this codebase (`useReaderStore`, etc).
   */
  defaultColorizationMode: ColorizationMode;
  setDefaultColorizationMode: (mode: ColorizationMode) => void;
}

/**
 * Persisted to localStorage so a refresh doesn't sign the user out.
 * setSession/clearSession also mirror into a cookie (session-cookie.ts) so
 * middleware.ts can gate protected routes — centralized here rather than in
 * every caller, so no future caller (e.g. a real sign-out flow) can forget it.
 */
export const useAuthStore = create<AuthState>()(
  persist(
    (set) => ({
      session: null,
      setSession: (session) => {
        setSessionCookie(session.token);
        set({ session });
        identifyUser(session.user.id);
        trackEvent('signed_in');
      },
      clearSession: () => {
        clearSessionCookie();
        set({ session: null });
        trackEvent('signed_out');
        resetAnalyticsIdentity();
      },
      defaultColorizationMode: 'auto',
      setDefaultColorizationMode: (mode) => set({ defaultColorizationMode: mode }),
    }),
    { name: 'clapy-auth' },
  ),
);
