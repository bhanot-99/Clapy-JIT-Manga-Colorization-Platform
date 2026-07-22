import type { HTMLAttributes, ReactNode } from 'react';

import { cn } from '@/lib/cn';

export interface CardProps extends HTMLAttributes<HTMLDivElement> {
  elevated?: boolean;
  interactive?: boolean;
  children: ReactNode;
}

/** Container primitive — design.md §4.3/§4.4 (rounded-lg, shadow-paper/shadow-lift). */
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
        'rounded-lg border border-ink-300 bg-paper-elevated p-6 shadow-paper',
        elevated && 'shadow-lift',
        interactive &&
          'ease-decel hover:shadow-lift cursor-pointer transition-shadow duration-motion-fast',
        className,
      )}
      {...props}
    >
      {children}
    </div>
  );
}
