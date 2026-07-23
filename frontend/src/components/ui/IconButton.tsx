import type { ButtonHTMLAttributes, ReactNode } from 'react';

import { cn } from '@/lib/cn';

export interface IconButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  icon: ReactNode;
  'aria-label': string;
}

/** Square, bordered, icon-only control — design.md v4 §7.1. Press mechanic, no label. */
export function IconButton({ icon, className, ...props }: IconButtonProps) {
  return (
    <button
      className={cn(
        'flex h-10 w-10 flex-shrink-0 items-center justify-center border-brut border-ink bg-paper text-ink shadow-brut-sm',
        'transition-[transform,box-shadow] duration-fast ease-brut',
        'hover:-translate-x-[2px] hover:-translate-y-[2px] hover:shadow-brut-sm-hover',
        'active:translate-x-[2px] active:translate-y-[2px] active:!shadow-brut-active',
        'focus-visible:outline focus-visible:outline-[3px] focus-visible:outline-offset-[3px] focus-visible:outline-volt',
        className,
      )}
      {...props}
    >
      {icon}
    </button>
  );
}
