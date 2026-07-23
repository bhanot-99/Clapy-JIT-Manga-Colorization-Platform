import type { HTMLAttributes, ReactNode } from 'react';

import { cn } from '@/lib/cn';

export interface CardProps extends HTMLAttributes<HTMLDivElement> {
  /** `shadow-brut-lg` for surfaces that genuinely float (auth card, hero demo, reader page). */
  elevated?: boolean;
  interactive?: boolean;
  children: ReactNode;
}

/**
 * Container primitive — design.md v4 §7.1/§4.4. Ink border + hard offset
 * shadow always on (brutalism doesn't do border-only-no-shadow); `interactive`
 * adds the press-mechanic lift on hover, matching every other pressable
 * brutalist surface.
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
        'border-brut border-ink bg-paper',
        elevated ? 'shadow-brut-lg' : 'shadow-brut',
        interactive &&
          cn(
            'cursor-pointer transition-[transform,box-shadow] duration-base ease-brut',
            'hover:-translate-x-1 hover:-translate-y-1',
            elevated ? 'hover:shadow-brut-lg-hover' : 'hover:shadow-brut-hover',
          ),
        className,
      )}
      {...props}
    >
      {children}
    </div>
  );
}
