import { create } from 'zustand';
import { persist } from 'zustand/middleware';

import { clearSessionCookie, setSessionCookie } from '@/lib/session-cookie';
import type { AuthSession } from '@/types/api';

interface AuthState {
  session: AuthSession | null;
  setSession: (session: AuthSession) => void;
  clearSession: () => void;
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
      },
      clearSession: () => {
        clearSessionCookie();
        set({ session: null });
      },
    }),
    { name: 'clapy-auth' },
  ),
);
