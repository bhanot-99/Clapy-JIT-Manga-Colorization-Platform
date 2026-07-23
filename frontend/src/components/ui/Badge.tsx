import type { HTMLAttributes, ReactNode } from 'react';

import { cn } from '@/lib/cn';

export interface BadgeProps extends HTMLAttributes<HTMLSpanElement> {
  tone?: 'ready' | 'live' | 'bw' | 'accent' | 'neutral';
  /** Status dot before the label. Defaults on for status tones, off for `neutral` (plain metadata tags). */
  dot?: boolean;
  children: ReactNode;
}

const TONE_CLASSES: Record<NonNullable<BadgeProps['tone']>, string> = {
  ready: 'bg-cyan text-[#052a2d] border-ink',
  live: 'bg-marker text-[#0c0c0c] border-[#0c0c0c]',
  bw: 'bg-transparent text-ink-mute border-ink',
  accent: 'bg-volt text-volt-ink border-ink',
  neutral: 'bg-transparent text-ink-soft border-ink',
};

/**
 * Status pill — design.md v4 §7.1/§7.6 (the reference's `.pill`). `tone="live"`
 * is reserved exclusively for the "colorizing now" signal — never decorative.
 * Color is never the only signal: every status tone pairs a dot with a word.
 */
export function Badge({ tone = 'neutral', dot, className, children, ...props }: BadgeProps) {
  const showDot = dot ?? tone !== 'neutral';
  return (
    <span
      className={cn(
        'inline-flex items-center gap-[5px] border-2 px-[7px] py-[3px] font-mono text-[0.6rem] font-bold uppercase tracking-[0.08em]',
        TONE_CLASSES[tone],
        className,
      )}
      {...props}
    >
      {showDot && (
        <span
          className={cn(
            'h-[6px] w-[6px] flex-shrink-0 rounded-full bg-current',
            tone === 'live' && 'animate-live',
          )}
          aria-hidden
        />
      )}
      {children}
    </span>
  );
}
