'use client';

import { motion } from 'framer-motion';
import { useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';

import { Button, Card, Input } from '@/components/ui';
import { authenticate } from '@/lib/api';
import { useAuthStore } from '@/store/useAuthStore';

type Mode = 'sign-in' | 'sign-up';

/**
 * Combined sign-in/sign-up form — design.md §7.4/§8.2. Tab-underline
 * transition uses framer-motion's shared `layoutId` (the idiomatic React
 * way to animate between two tab positions without manual coordinate math).
 *
 * `/browse` now exists and is the first real protected route (P7.11-7.13),
 * so success redirects there — the redirect also fires on mount for anyone
 * who already has a session and lands back on `/auth` directly. `/library`
 * (design.md §8.2's originally stated target) is still a Phase 8 stub.
 */
export function AuthForm() {
  const router = useRouter();
  const [mode, setMode] = useState<Mode>('sign-in');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const setSession = useAuthStore((state) => state.setSession);
  const session = useAuthStore((state) => state.session);

  useEffect(() => {
    if (session) router.replace('/browse');
  }, [session, router]);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    if (!email || !password) {
      setError('Email and password are required.');
      return;
    }
    setLoading(true);
    try {
      const nextSession = await authenticate(email, password);
      setSession(nextSession);
    } catch {
      setError('Something went wrong. Please try again.');
    } finally {
      setLoading(false);
    }
  }

  return (
    <Card elevated className="mx-auto max-w-md">
      <div
        role="tablist"
        aria-label="Sign in or sign up"
        className="relative mb-6 flex border-b border-ink-300"
      >
        {(['sign-in', 'sign-up'] as const).map((tab) => (
          <button
            key={tab}
            role="tab"
            id={`auth-tab-${tab}`}
            aria-controls="auth-tabpanel"
            onClick={() => setMode(tab)}
            className="relative flex-1 pb-3 text-body-sm font-medium capitalize text-ink-700 aria-selected:text-accent"
            aria-selected={mode === tab}
          >
            {tab === 'sign-in' ? 'Sign in' : 'Sign up'}
            {mode === tab && (
              <motion.div
                layoutId="auth-tab-underline"
                className="absolute inset-x-0 -bottom-px h-0.5 bg-accent"
                transition={{ duration: 0.25, ease: [0.16, 1, 0.3, 1] }}
              />
            )}
          </button>
        ))}
      </div>

      <form
        id="auth-tabpanel"
        role="tabpanel"
        aria-labelledby={`auth-tab-${mode}`}
        onSubmit={handleSubmit}
        className="flex flex-col gap-4"
      >
        <Input
          label="Email"
          type="email"
          value={email}
          onChange={(event) => setEmail(event.target.value)}
          autoComplete="email"
        />
        <Input
          label="Password"
          type="password"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          autoComplete={mode === 'sign-in' ? 'current-password' : 'new-password'}
          error={error ?? undefined}
        />
        <Button type="submit" loading={loading} className="mt-2 w-full">
          {mode === 'sign-in' ? 'Sign in' : 'Create account'}
        </Button>
      </form>
    </Card>
  );
}
