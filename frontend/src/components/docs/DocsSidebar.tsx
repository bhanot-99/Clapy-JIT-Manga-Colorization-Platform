'use client';

import type { Route } from 'next';
import Link from 'next/link';
import { usePathname } from 'next/navigation';

import { cn } from '@/lib/cn';

const DOCS_NAV = [
  { href: '/docs', label: 'Overview' },
  { href: '/docs/getting-started', label: 'Getting started' },
  { href: '/docs/architecture', label: 'Architecture' },
  { href: '/docs/api-reference', label: 'API reference' },
  { href: '/docs/operations', label: 'Operations' },
  { href: '/docs/write-up', label: 'Build write-up' },
] as const;

/** Left-rail docs nav — design.md v4 tokens, own layout (not in design.md's original route map). */
export function DocsSidebar() {
  const pathname = usePathname();

  return (
    <nav className="min-[901px]:sticky min-[901px]:top-[90px] min-[901px]:self-start">
      <div className="mb-3 font-mono text-[0.72rem] font-bold uppercase tracking-[0.18em] text-ink-mute">
        § Docs
      </div>
      <ul className="flex flex-row flex-wrap gap-1.5 border-brut border-ink bg-paper p-1.5 shadow-brut-sm min-[901px]:flex-col min-[901px]:gap-0.5 min-[901px]:border-0 min-[901px]:bg-transparent min-[901px]:p-0 min-[901px]:shadow-none">
        {DOCS_NAV.map(({ href, label }) => {
          const active = href === '/docs' ? pathname === '/docs' : pathname?.startsWith(href);
          return (
            <li key={href}>
              {/* Next's typedRoutes doesn't scan .mdx page files (verified:
                  these routes never appear in .next/types/routes.d.ts even
                  after a full dev-server recompile), so every real route
                  under app/docs (page.mdx) needs this cast. */}
              <Link
                href={href as Route}
                className={cn(
                  'block whitespace-nowrap px-3 py-2 font-mono text-[0.8rem] font-bold uppercase tracking-[0.04em] transition-colors duration-fast',
                  active
                    ? 'border-brut border-ink bg-ink text-bone shadow-brut-sm min-[901px]:border-0 min-[901px]:bg-transparent min-[901px]:text-volt min-[901px]:shadow-none'
                    : 'border-brut border-transparent text-ink-soft hover:text-ink',
                )}
              >
                {label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
