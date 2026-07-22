import type { HTMLAttributes, ReactNode } from 'react';

import { cn } from '@/lib/cn';

export interface BadgeProps extends HTMLAttributes<HTMLSpanElement> {
  tone?: 'accent' | 'neutral' | 'marker' | 'success';
  children: ReactNode;
}

const TONE_CLASSES: Record<NonNullable<BadgeProps['tone']>, string> = {
  accent: 'bg-accent-soft text-accent',
  neutral: 'bg-ink-300/30 text-ink-700',
  marker: 'bg-marker/15 text-marker',
  success: 'bg-success/15 text-success',
};

/**
 * Tag/chip primitive — design.md §7.1. `tone="marker"` is reserved for the
 * "colorizing now" indicator (design.md §2.2) — never use it decoratively.
 */
export function Badge({ tone = 'neutral', className, children, ...props }: BadgeProps) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-sm px-2 py-0.5 text-caption font-medium',
        TONE_CLASSES[tone],
        className,
      )}
      {...props}
    >
      {children}
    </span>
  );
}
