import { forwardRef, useId } from 'react';
import type { InputHTMLAttributes } from 'react';

import { cn } from '@/lib/cn';

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  label: string;
  error?: string;
  hint?: string;
}

/**
 * Text input primitive — design.md v4 §7.1. Mono uppercase label, inset
 * field on `--bone` against the `--paper` card it sits in, focus casts
 * `shadow-brut-sm` instead of a border-color change (brutalism signals
 * state with shadow/press, not color alone).
 */
export const Input = forwardRef<HTMLInputElement, InputProps>(
  ({ label, error, hint, id, className, ...props }, ref) => {
    const generatedId = useId();
    const inputId = id ?? generatedId;

    return (
      <div className="flex flex-col gap-[7px]">
        <label
          htmlFor={inputId}
          className="font-mono text-[0.68rem] font-bold uppercase tracking-[0.08em] text-ink-mute"
        >
          {label}
        </label>
        <input
          ref={ref}
          id={inputId}
          aria-invalid={Boolean(error)}
          aria-describedby={error ? `${inputId}-error` : hint ? `${inputId}-hint` : undefined}
          className={cn(
            'h-[46px] border-brut border-ink bg-bone px-[14px] font-body text-[0.95rem] text-ink placeholder:text-ink-mute',
            'transition-shadow duration-fast ease-brut focus-visible:shadow-brut-sm focus-visible:outline-none',
            error && 'shadow-[4px_4px_0_var(--marker)]',
            className,
          )}
          {...props}
        />
        {error ? (
          <p id={`${inputId}-error`} className="font-mono text-[0.72rem] text-marker">
            {error}
          </p>
        ) : hint ? (
          <p id={`${inputId}-hint`} className="font-mono text-[0.72rem] text-ink-mute">
            {hint}
          </p>
        ) : null}
      </div>
    );
  },
);
Input.displayName = 'Input';
