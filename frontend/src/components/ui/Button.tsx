'use client';

import { motion } from 'framer-motion';
import type { ButtonHTMLAttributes, ReactNode } from 'react';

import { cn } from '@/lib/cn';

import { Spinner } from './Spinner';

type NativeButtonProps = Omit<
  ButtonHTMLAttributes<HTMLButtonElement>,
  'onDrag' | 'onDragStart' | 'onDragEnd' | 'onAnimationStart' | 'onAnimationEnd'
>;

export interface ButtonProps extends NativeButtonProps {
  variant?: 'primary' | 'secondary' | 'ghost' | 'danger';
  size?: 'sm' | 'md' | 'lg';
  loading?: boolean;
  children: ReactNode;
}

const VARIANT_CLASSES: Record<NonNullable<ButtonProps['variant']>, string> = {
  primary: 'bg-accent text-white hover:bg-accent-hover',
  secondary: 'bg-paper-elevated text-ink-900 border border-ink-300 hover:bg-accent-soft',
  ghost: 'bg-transparent text-ink-900 hover:bg-accent-soft',
  danger: 'bg-danger text-white hover:opacity-90',
};

const SIZE_CLASSES: Record<NonNullable<ButtonProps['size']>, string> = {
  // sm is 36px, not the 32px it used to be — closer to a real touch target for
  // infrequent secondary actions (e.g. the marketing header's "Sign in"). Prefer
  // md/lg for anything tapped often or that needs full 44px compliance.
  sm: 'h-9 px-3 text-body-sm',
  md: 'h-10 px-4 text-body',
  lg: 'h-12 px-6 text-body-lg',
};

/** Primary action button — design.md §7.1. Tap/hover feel via Framer Motion, capped at motion-fast/base tokens. */
export function Button({
  variant = 'primary',
  size = 'md',
  loading = false,
  disabled,
  className,
  children,
  ...props
}: ButtonProps) {
  return (
    <motion.button
      whileHover={disabled || loading ? undefined : { scale: 1.02 }}
      whileTap={disabled || loading ? undefined : { scale: 0.98 }}
      transition={{ duration: 0.15, ease: [0.16, 1, 0.3, 1] }}
      disabled={disabled || loading}
      className={cn(
        'ease-decel inline-flex items-center justify-center gap-2 rounded-md font-body font-medium transition-colors duration-motion-fast disabled:cursor-not-allowed disabled:opacity-50',
        VARIANT_CLASSES[variant],
        SIZE_CLASSES[size],
        className,
      )}
      {...props}
    >
      {loading && <Spinner size="sm" label="Loading" />}
      {children}
    </motion.button>
  );
}
