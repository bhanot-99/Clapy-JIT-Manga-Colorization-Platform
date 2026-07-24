import type { ReactNode } from 'react';

import { DocsSidebar } from '@/components/docs/DocsSidebar';
import { Footer } from '@/components/layout/Footer';
import { Header } from '@/components/layout/Header';

/**
 * Docs shell (P10.8) — public, unauthenticated, same persistent
 * Header/Ticker/Footer chrome as the rest of the app plus a left-rail nav.
 * Content lives in sibling `page.mdx` files, styled via `src/mdx-components.tsx`.
 */
export default function DocsLayout({ children }: { children: ReactNode }) {
  return (
    <>
      <Header variant="marketing" />
      <div className="mx-auto grid max-w-[1320px] grid-cols-1 gap-8 px-4 py-[clamp(30px,5vw,54px)] sm:px-6 lg:px-10 min-[901px]:grid-cols-[200px_1fr]">
        <DocsSidebar />
        <main className="min-w-0 pb-16">{children}</main>
      </div>
      <Footer />
    </>
  );
}
