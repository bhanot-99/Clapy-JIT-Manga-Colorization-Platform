'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

import { Button } from '@/components/ui';
import { cn } from '@/lib/cn';

import { ThemeToggle } from './ThemeToggle';

export interface HeaderProps {
  /** 'minimal' is logo + theme toggle only — design.md §8.2's Auth header ("Header: Logo"). */
  variant?: 'marketing' | 'minimal' | 'app';
}

const APP_NAV = [
  { href: '/browse', label: 'Browse' },
  { href: '/library', label: 'Library' },
  { href: '/profile', label: 'Profile' },
] as const;

/** design.md §8.1 (marketing) / §8.3 (app shell) header row. */
export function Header({ variant = 'marketing' }: HeaderProps) {
  const pathname = usePathname();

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

        {variant === 'minimal' && (
          <nav className="flex items-center gap-4">
            <ThemeToggle />
          </nav>
        )}

        {variant === 'app' && (
          <nav className="flex items-center gap-6">
            {APP_NAV.map(({ href, label }) => (
              <Link
                key={href}
                href={href}
                className={cn(
                  'text-body-sm font-medium transition-colors',
                  pathname?.startsWith(href) ? 'text-accent' : 'text-ink-700 hover:text-ink-900',
                )}
              >
                {label}
              </Link>
            ))}
            <ThemeToggle />
          </nav>
        )}
      </div>
    </header>
  );
}
