'use client';

import { motion } from 'framer-motion';
import { useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';

import { Button, Card, Input } from '@/components/ui';
import { cn } from '@/lib/cn';
import { authenticate, signup } from '@/lib/api';
import { useAuthStore } from '@/store/useAuthStore';

type Mode = 'sign-in' | 'sign-up';

const COPY: Record<Mode, { title: string; desc: string; submit: string }> = {
  'sign-in': {
    title: 'Welcome back.',
    desc: 'Sign in — your in-progress reads dispatch to color immediately.',
    submit: 'Sign in',
  },
  'sign-up': {
    title: 'Make an account.',
    desc: 'Start reading in color in under a minute.',
    submit: 'Create account',
  },
};

/**
 * Combined sign-in/sign-up form — design.md v4 §7.4/§8.2. The tab indicator
 * is a Framer Motion `layoutId` slider (emil-design-eng: transitions, not
 * keyframes, so rapid tab switching retargets smoothly instead of restarting).
 *
 * `name` is UI-only for now — `/auth/signup` (P8.12) only accepts
 * email/password, mirroring `/auth/login` exactly, since there's still no
 * `users` table to store a display name in; kept in the form so the field
 * is ready to wire up the moment one exists.
 */
export function AuthForm() {
  const router = useRouter();
  const [mode, setMode] = useState<Mode>('sign-in');
  const [name, setName] = useState('');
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
      const nextSession =
        mode === 'sign-up' ? await signup(email, password) : await authenticate(email, password);
      setSession(nextSession);
    } catch {
      setError('Something went wrong. Please try again.');
    } finally {
      setLoading(false);
    }
  }

  return (
    <Card elevated className="mx-auto w-full max-w-[440px]">
      <div className="px-7 pt-[26px]">
        <div className="mb-3.5 inline-flex items-center gap-2 font-mono text-[0.72rem] font-bold uppercase tracking-[0.18em]">
          <span className="h-2 w-2 animate-live rounded-full bg-marker" />
          /auth
        </div>
        <h2 className="font-display text-[1.7rem] font-black uppercase leading-[0.95] tracking-[-0.02em]">
          {COPY[mode].title}
        </h2>
        <p className="mt-2 font-mono text-[0.9rem] tracking-[0.02em] text-ink-mute">
          {COPY[mode].desc}
        </p>
      </div>

      <div
        role="tablist"
        aria-label="Sign in or sign up"
        className="relative mx-7 mt-[22px] flex overflow-hidden border-brut border-ink"
      >
        {(['sign-in', 'sign-up'] as const).map((tab) => (
          <button
            key={tab}
            role="tab"
            id={`auth-tab-${tab}`}
            aria-controls="auth-tabpanel"
            onClick={() => setMode(tab)}
            aria-selected={mode === tab}
            className={cn(
              'relative z-[2] flex-1 py-[11px] font-mono text-[0.8rem] font-bold uppercase tracking-[0.05em] transition-colors duration-200',
              mode === tab ? 'text-volt-ink' : 'text-ink-soft',
            )}
          >
            {tab === 'sign-in' ? 'Sign in' : 'Sign up'}
          </button>
        ))}
        <motion.div
          layout
          layoutDependency={mode}
          transition={{ duration: 0.3, ease: [0.16, 1, 0.3, 1] }}
          className="absolute inset-y-0 z-[1] w-1/2 bg-volt"
          style={{ left: mode === 'sign-up' ? '50%' : 0 }}
        />
      </div>

      <form
        id="auth-tabpanel"
        role="tabpanel"
        aria-labelledby={`auth-tab-${mode}`}
        onSubmit={handleSubmit}
        className="flex flex-col gap-4 px-7 pb-7 pt-6"
      >
        {mode === 'sign-up' && (
          <Input
            label="Name"
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="What should we call you?"
            autoComplete="name"
          />
        )}
        <Input
          label="Email"
          type="email"
          value={email}
          onChange={(event) => setEmail(event.target.value)}
          placeholder="you@example.com"
          autoComplete="email"
        />
        <Input
          label="Password"
          type="password"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          placeholder="••••••••••"
          autoComplete={mode === 'sign-in' ? 'current-password' : 'new-password'}
          error={error ?? undefined}
        />
        <Button type="submit" block loading={loading} className="mt-1.5">
          {COPY[mode].submit} <span aria-hidden>→</span>
        </Button>
        <p className="mt-1 text-center font-mono text-[0.68rem] tracking-[0.04em] text-ink-mute">
          SECURED · NEURAL PALETTE ENGINE
        </p>
      </form>
    </Card>
  );
}
