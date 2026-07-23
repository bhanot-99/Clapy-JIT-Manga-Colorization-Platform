import { Loader2 } from 'lucide-react';

export interface SpinnerProps {
  size?: 'sm' | 'md' | 'lg';
  /** Screen-reader-only label; the spinner itself is decorative (aria-hidden). */
  label?: string;
}

const SIZE_PX: Record<NonNullable<SpinnerProps['size']>, number> = {
  sm: 14,
  md: 20,
  lg: 28,
};

/** Loading indicator — design.md §7.1. */
export function Spinner({ size = 'md', label = 'Loading' }: SpinnerProps) {
  return (
    <span role="status" className="inline-flex items-center">
      <Loader2 aria-hidden className="animate-spin text-current" size={SIZE_PX[size]} />
      <span className="sr-only">{label}</span>
    </span>
  );
}
