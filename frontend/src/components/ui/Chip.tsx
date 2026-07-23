import type { ButtonHTMLAttributes, ReactNode } from 'react';

import { cn } from '@/lib/cn';

export interface ChipProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  active?: boolean;
  children: ReactNode;
}

/** Filter chip — design.md v4 §7.1. Bordered, volt fill when active, press mechanic. */
export function Chip({ active = false, className, children, ...props }: ChipProps) {
  return (
    <button
      type="button"
      aria-pressed={active}
      className={cn(
        'border-brut border-ink px-[14px] py-[8px] font-mono text-[0.74rem] font-bold uppercase tracking-[0.05em] shadow-brut-sm',
        'transition-[transform,box-shadow,background-color,color] duration-fast ease-brut',
        'hover:-translate-x-[2px] hover:-translate-y-[2px] hover:shadow-brut-sm-hover',
        active ? 'bg-volt text-volt-ink' : 'bg-paper text-ink',
        className,
      )}
      {...props}
    >
      {children}
    </button>
  );
}
