'use client';

import { useRef } from 'react';
import type { ButtonHTMLAttributes, MouseEvent, ReactNode } from 'react';

import { cn } from '@/lib/cn';
import { prefersFinePointer, prefersReducedMotion } from '@/lib/motion';

import { Spinner } from './Spinner';

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: 'primary' | 'ink' | 'ghost';
  size?: 'sm' | 'md';
  block?: boolean;
  loading?: boolean;
  children: ReactNode;
}

const VARIANT_CLASSES: Record<NonNullable<ButtonProps['variant']>, string> = {
  primary: 'bg-volt text-volt-ink',
  ink: 'bg-ink text-bone',
  ghost: 'bg-paper text-ink',
};

const SIZE_CLASSES: Record<NonNullable<ButtonProps['size']>, string> = {
  sm: 'h-9 px-4 text-[0.76rem] shadow-brut-sm hover:shadow-brut-sm-hover',
  md: 'h-[52px] px-[26px] text-[0.86rem] shadow-brut hover:shadow-brut-hover',
};

/**
 * design.md v4 §7.1 — mono uppercase label, ink border, hard offset shadow.
 * Press mechanic (hover lifts, active slams) is pure CSS transform/shadow so
 * it never depends on JS. Magnetic pull (primary/ink, pointer:fine, no
 * reduced-motion) writes `transform`/`boxShadow` directly on the node rather
 * than through React state, per emil-design-eng's perf guidance — a
 * mousemove-driven re-render would recalc the whole subtree every frame.
 */
export function Button({
  variant = 'primary',
  size = 'md',
  block = false,
  loading = false,
  disabled,
  className,
  children,
  onMouseMove,
  onMouseLeave,
  ...props
}: ButtonProps) {
  const ref = useRef<HTMLButtonElement>(null);
  const magnetic = variant !== 'ghost';

  function handleMouseMove(event: MouseEvent<HTMLButtonElement>) {
    onMouseMove?.(event);
    if (!magnetic || !ref.current) return;
    if (prefersReducedMotion() || !prefersFinePointer()) return;
    const r = ref.current.getBoundingClientRect();
    const mx = (event.clientX - r.left - r.width / 2) * 0.25;
    const my = (event.clientY - r.top - r.height / 2) * 0.35;
    ref.current.style.transform = `translate(${mx - 3}px, ${my - 3}px)`;
    ref.current.style.boxShadow = '9px 9px 0 var(--ink)';
  }

  function handleMouseLeave(event: MouseEvent<HTMLButtonElement>) {
    onMouseLeave?.(event);
    if (!ref.current) return;
    ref.current.style.transform = '';
    ref.current.style.boxShadow = '';
  }

  return (
    <button
      ref={ref}
      disabled={disabled || loading}
      onMouseMove={handleMouseMove}
      onMouseLeave={handleMouseLeave}
      className={cn(
        'inline-flex items-center justify-center gap-2.5 whitespace-nowrap border-brut border-ink font-mono font-bold uppercase tracking-[0.06em]',
        'transition-[transform,box-shadow] duration-fast ease-brut',
        'hover:-translate-x-[3px] hover:-translate-y-[3px]',
        'active:translate-x-[3px] active:translate-y-[3px] active:!shadow-brut-active',
        'focus-visible:outline focus-visible:outline-[3px] focus-visible:outline-offset-[3px] focus-visible:outline-volt',
        'disabled:cursor-not-allowed disabled:opacity-50 disabled:hover:translate-x-0 disabled:hover:translate-y-0',
        VARIANT_CLASSES[variant],
        SIZE_CLASSES[size],
        block && 'w-full',
        className,
      )}
      {...props}
    >
      {loading && <Spinner size="sm" label="Loading" />}
      {children}
    </button>
  );
}
