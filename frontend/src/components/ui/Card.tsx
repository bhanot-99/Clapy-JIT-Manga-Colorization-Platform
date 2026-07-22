import type { HTMLAttributes, ReactNode } from 'react';

import { cn } from '@/lib/cn';

export interface CardProps extends HTMLAttributes<HTMLDivElement> {
  elevated?: boolean;
  interactive?: boolean;
  children: ReactNode;
}

/**
 * Container primitive — design.md §4.3/§4.4 (rounded-lg). No shadow by
 * default: a border-only card in a dense grid reads cleaner than elevation
 * everywhere. Use `elevated` for surfaces that genuinely float (a form
 * panel on an empty page); `interactive` adds hover-lift without a resting
 * shadow, for grid items.
 */
export function Card({
  elevated = false,
  interactive = false,
  className,
  children,
  ...props
}: CardProps) {
  return (
    <div
      className={cn(
        'rounded-lg border border-ink-300 bg-paper-elevated p-6',
        elevated && 'shadow-paper',
        interactive &&
          'ease-decel cursor-pointer transition-shadow duration-motion-fast hover:shadow-lift',
        className,
      )}
      {...props}
    >
      {children}
    </div>
  );
}
