import Link from 'next/link';

import { Button } from '@/components/ui';

import { ThemeToggle } from './ThemeToggle';

export interface HeaderProps {
  /** 'app' (persistent Browse/Library/Profile nav) is fleshed out in Phase 7.12. */
  variant?: 'marketing' | 'app';
}

/** design.md §8.1 header row: Logo · About  [Sign in]. */
export function Header({ variant = 'marketing' }: HeaderProps) {
  return (
    <header className="sticky top-0 z-40 border-b border-ink-300/60 bg-paper/80 backdrop-blur">
      <div className="mx-auto flex h-16 max-w-[1280px] items-center justify-between px-4 sm:px-6 lg:px-8">
        <Link href="/" className="font-display text-display-sm font-bold tracking-tight">
          CLAPY
        </Link>

        {variant === 'marketing' && (
          <nav className="flex items-center gap-4">
            <a
              href="#how-it-works"
              className="hidden text-body-sm text-ink-700 transition-colors hover:text-ink-900 sm:inline"
            >
              About
            </a>
            <ThemeToggle />
            <Link href="/auth">
              <Button size="sm">Sign in</Button>
            </Link>
          </nav>
        )}
      </div>
    </header>
  );
}
