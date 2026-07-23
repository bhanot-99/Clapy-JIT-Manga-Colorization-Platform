import type { HTMLAttributes, ReactNode } from 'react';

import { cn } from '@/lib/cn';

export interface BadgeProps extends HTMLAttributes<HTMLSpanElement> {
  tone?: 'accent' | 'neutral' | 'marker' | 'success';
  children: ReactNode;
}

const TONE_CLASSES: Record<NonNullable<BadgeProps['tone']>, string> = {
  accent: 'bg-blue-50 text-blue-700 dark:bg-blue-950 dark:text-blue-300',
  neutral: 'bg-gray-100 text-gray-700 dark:bg-gray-800 dark:text-gray-300',
  marker: 'bg-red-50 text-red-700 dark:bg-red-950 dark:text-red-300',
  success: 'bg-green-50 text-green-700 dark:bg-green-950 dark:text-green-300',
};

/**
 * Tag/chip primitive — design.md §7.1. `tone="marker"` is reserved for the
 * "colorizing now" indicator — never use it decoratively.
 */
export function Badge({ tone = 'neutral', className, children, ...props }: BadgeProps) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded px-2 py-0.5 text-xs font-medium',
        TONE_CLASSES[tone],
        className,
      )}
      {...props}
    >
      {children}
    </span>
  );
}
