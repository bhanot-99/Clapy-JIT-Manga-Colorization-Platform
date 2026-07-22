import { cn } from '@/lib/cn';

export interface SkeletonProps {
  width?: string | number;
  height?: string | number;
  rounded?: 'sm' | 'md' | 'lg' | 'full';
  className?: string;
}

const ROUNDED_CLASSES: Record<NonNullable<SkeletonProps['rounded']>, string> = {
  sm: 'rounded-sm',
  md: 'rounded-md',
  lg: 'rounded-lg',
  full: 'rounded-full',
};

/**
 * Loader block — design.md §7.1/§5.3. Uses the `.skeleton` shimmer utility
 * already defined in globals.css ("ink bleeding through paper", not a
 * flashy generic skeleton) — this component just gives it typed width/
 * height/rounded props instead of hand-writing the class each time.
 */
export function Skeleton({ width, height, rounded = 'md', className }: SkeletonProps) {
  return (
    <div
      role="presentation"
      aria-hidden
      style={{ width, height }}
      className={cn('skeleton', ROUNDED_CLASSES[rounded], className)}
    />
  );
}
