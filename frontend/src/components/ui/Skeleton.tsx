import { cn } from '@/lib/cn';

export interface SkeletonProps {
  width?: string | number;
  height?: string | number;
  className?: string;
}

/**
 * Loader block — design.md v4 §7.1. Sharp corners (brutalism has no radius
 * scale to pick from), bordered like every other surface, Tailwind's stock
 * `animate-pulse` for the shimmer.
 */
export function Skeleton({ width, height, className }: SkeletonProps) {
  return (
    <div
      role="presentation"
      aria-hidden
      style={{ width, height }}
      className={cn('animate-pulse border-brut border-ink bg-paper', className)}
    />
  );
}
