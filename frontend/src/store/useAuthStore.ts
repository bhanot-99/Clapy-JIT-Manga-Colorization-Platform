import { create } from 'zustand';
import { persist } from 'zustand/middleware';

import type { AuthSession } from '@/types/api';

interface AuthState {
  session: AuthSession | null;
  setSession: (session: AuthSession) => void;
  clearSession: () => void;
}

/** Persisted to localStorage so a refresh doesn't sign the user out. */
export const useAuthStore = create<AuthState>()(
  persist(
    (set) => ({
      session: null,
      setSession: (session) => set({ session }),
      clearSession: () => set({ session: null }),
    }),
    { name: 'clapy-auth' },
  ),
);
