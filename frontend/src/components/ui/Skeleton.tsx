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

/** Loader block — design.md §7.1. Plain Tailwind `animate-pulse`, no custom CSS. */
export function Skeleton({ width, height, rounded = 'md', className }: SkeletonProps) {
  return (
    <div
      role="presentation"
      aria-hidden
      style={{ width, height }}
      className={cn(
        'animate-pulse bg-gray-200 dark:bg-gray-800',
        ROUNDED_CLASSES[rounded],
        className,
      )}
    />
  );
}
