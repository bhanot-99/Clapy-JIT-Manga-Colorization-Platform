import Link from 'next/link';

import { Button } from '@/components/ui';

const HEADLINE = 'Color arrives in a blink.';

/** Landing hero (design.md §8.1). Plain static content — no motion library. */
export function Hero() {
  return (
    <section className="flex min-h-[90dvh] items-center justify-center px-4 sm:px-6 lg:px-8">
      <div className="mx-auto max-w-3xl text-center">
        <p className="mb-4 text-xs font-medium uppercase tracking-widest text-blue-600 dark:text-blue-400">
          Neural Palette
        </p>
        <h1 className="text-5xl font-bold leading-tight sm:text-7xl">{HEADLINE}</h1>
        <p className="mx-auto mt-6 max-w-prose text-lg text-gray-600 dark:text-gray-400">
          A stateless AI middleware that colorizes black-and-white manga in real time. Be a
          calculator, not a hard drive.
        </p>
        <div className="mt-10">
          <Link href="/auth">
            <Button size="lg">Get started →</Button>
          </Link>
        </div>
      </div>
    </section>
  );
}
