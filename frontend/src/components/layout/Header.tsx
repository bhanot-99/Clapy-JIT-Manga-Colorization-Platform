'use client';

import { AnimatePresence, motion } from 'framer-motion';
import { Menu, X } from 'lucide-react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useState } from 'react';

import { Button, IconButton } from '@/components/ui';
import { cn } from '@/lib/cn';

import { ThemeToggle } from './ThemeToggle';
import { Ticker } from './Ticker';

export interface HeaderProps {
  /** 'minimal' is logo + theme toggle only — design.md v4 §8.2's Auth header. */
  variant?: 'marketing' | 'minimal' | 'app';
}

const APP_NAV = [
  { href: '/browse', label: 'Browse' },
  { href: '/library', label: 'Library' },
  { href: '/profile', label: 'Profile' },
] as const;

type HeaderRoute = '/browse' | '/library' | '/profile' | '/auth';

const SHEET_LINKS: Record<HeaderProps['variant'] & string, { href: HeaderRoute; label: string }[]> =
  {
    marketing: [
      { href: '/browse', label: 'Browse' },
      { href: '/auth', label: 'Sign in' },
    ],
    app: [...APP_NAV],
    minimal: [{ href: '/auth', label: 'Sign in' }],
  };

function BrandMark() {
  return (
    <Link href="/" className="group flex flex-shrink-0 select-none items-center gap-2.5">
      <div className="flex h-[34px] w-[34px] items-center justify-center border-brut border-ink bg-volt shadow-brut-sm transition-transform duration-fast ease-brut group-hover:-translate-x-0.5 group-hover:-translate-y-0.5">
        <span className="font-display text-xl font-black leading-none text-volt-ink">C</span>
      </div>
      <span className="font-display text-[1.15rem] font-black tracking-[-0.03em]">
        CLAP<span className="text-volt">Y</span>
      </span>
    </Link>
  );
}

/** design.md v4 §7.6 header row + persistent Ticker + mobile brutalist sheet. */
export function Header({ variant = 'marketing' }: HeaderProps) {
  const pathname = usePathname();
  const [sheetOpen, setSheetOpen] = useState(false);
  const links = SHEET_LINKS[variant];

  return (
    <>
      <header className="sticky top-0 z-40 border-b-brut border-ink bg-bone">
        <div className="mx-auto flex h-[66px] max-w-[1320px] items-center gap-3.5 px-4 sm:px-6 lg:px-10">
          <BrandMark />

          {variant === 'app' && (
            <nav className="ml-auto hidden gap-0.5 min-[721px]:flex">
              {APP_NAV.map(({ href, label }) => {
                const active = pathname?.startsWith(href);
                return (
                  <Link
                    key={href}
                    href={href}
                    className={cn(
                      'border-brut border-transparent px-[13px] py-2 font-mono text-[0.78rem] font-bold uppercase tracking-[0.06em] transition-colors duration-fast',
                      active
                        ? 'border-ink bg-ink text-bone shadow-brut-sm'
                        : 'text-ink-soft hover:text-ink',
                    )}
                  >
                    {label}
                  </Link>
                );
              })}
            </nav>
          )}

          <div
            className={cn('flex items-center gap-2.5', variant === 'app' ? 'ml-1.5' : 'ml-auto')}
          >
            {variant === 'marketing' && (
              <a
                href="#how-it-works"
                className="hidden font-mono text-[0.78rem] font-bold uppercase tracking-[0.06em] text-ink-soft hover:text-ink min-[721px]:inline"
              >
                About
              </a>
            )}
            <ThemeToggle />
            {variant === 'marketing' && (
              <Link href="/auth" className="hidden min-[721px]:inline-flex">
                <Button size="sm">Sign in</Button>
              </Link>
            )}
            <IconButton
              icon={<Menu size={20} strokeWidth={2.5} />}
              aria-label="Open menu"
              className="min-[721px]:hidden"
              onClick={() => setSheetOpen(true)}
            />
          </div>
        </div>
      </header>

      <Ticker />

      <AnimatePresence>
        {sheetOpen && (
          <motion.div
            initial={{ opacity: 0, y: -12 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -12 }}
            transition={{ duration: 0.3, ease: [0.16, 1, 0.3, 1] }}
            className="fixed inset-x-0 bottom-0 top-[66px] z-[55] border-t-brut border-ink bg-bone p-[22px] min-[721px]:hidden"
          >
            <div className="flex justify-end">
              <IconButton
                icon={<X size={20} strokeWidth={2.5} />}
                aria-label="Close menu"
                onClick={() => setSheetOpen(false)}
              />
            </div>
            <nav className="mt-2 flex flex-col">
              {links.map(({ href, label }) => (
                <Link
                  key={href}
                  href={href}
                  onClick={() => setSheetOpen(false)}
                  className={cn(
                    'flex items-center justify-between border-b-brut border-ink py-4 font-display text-[1.8rem] font-black uppercase tracking-[-0.02em]',
                    pathname?.startsWith(href) ? 'text-volt' : 'text-ink',
                  )}
                >
                  {label}
                  <span className="font-mono text-[0.9rem] text-ink-mute">{href}</span>
                </Link>
              ))}
            </nav>
          </motion.div>
        )}
      </AnimatePresence>
    </>
  );
}
