'use client';

import { cn } from '@/lib/cn';

export interface ToggleOption<T extends string> {
  value: T;
  label: string;
}

export interface ToggleProps<T extends string> {
  options: readonly ToggleOption<T>[];
  value: T;
  onChange: (value: T) => void;
  'aria-label': string;
  className?: string;
}

/**
 * Segmented binary/multi switch — design.md v4 §7.1. Used for the
 * Colorized ⇄ Simple reading-mode control on `<LibraryCard>`, `<ReaderChrome>`,
 * and Profile's default-mode row (design.md §7.5).
 */
export function Toggle<T extends string>({
  options,
  value,
  onChange,
  className,
  ...props
}: ToggleProps<T>) {
  return (
    <div
      role="group"
      className={cn('inline-flex overflow-hidden border-brut border-ink shadow-brut-sm', className)}
      {...props}
    >
      {options.map((option) => {
        const active = option.value === value;
        return (
          <button
            key={option.value}
            type="button"
            aria-pressed={active}
            onClick={() => onChange(option.value)}
            className={cn(
              'px-[11px] py-[7px] font-mono text-[0.66rem] font-bold uppercase tracking-[0.04em] transition-colors duration-fast',
              active ? 'bg-ink text-bone' : 'bg-paper text-ink-soft hover:text-ink',
            )}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}
