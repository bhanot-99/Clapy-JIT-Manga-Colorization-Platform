'use client';

import Link from 'next/link';
import { useEffect, useRef } from 'react';

import { ColorizeDemo } from '@/components/landing/ColorizeDemo';
import { Button } from '@/components/ui';
import { prefersReducedMotion } from '@/lib/motion';

const STATS = [
  { value: '~350', unit: 'ms', label: 'Page → color' },
  { value: '1.2M', unit: '', label: 'Panels rendered' },
  { value: '24', unit: '', label: 'Series live' },
];

/**
 * Landing hero — design.md v4 §8.1. Headline clip-reveals via GSAP (lines
 * slide up from inside `overflow-hidden` masks); if GSAP fails to load or
 * motion is reduced, the headline renders fully visible immediately — no
 * content ever stays hidden waiting on a script (design.md §5.5).
 */
export function Hero() {
  const linesRef = useRef<(HTMLSpanElement | null)[]>([]);

  useEffect(() => {
    if (prefersReducedMotion()) return;
    let cancelled = false;
    import('gsap').then(({ gsap }) => {
      if (cancelled) return;
      const lines = linesRef.current.filter(Boolean);
      gsap.set(lines, { yPercent: 110 });
      gsap.to(lines, { yPercent: 0, duration: 0.9, ease: 'power4.out', stagger: 0.09, delay: 0.1 });
    });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <section className="py-[clamp(44px,7vw,88px)] pb-[clamp(30px,5vw,56px)]">
      <div className="mx-auto grid max-w-[1320px] grid-cols-1 items-center gap-[clamp(28px,4vw,56px)] px-4 max-[900px]:grid-cols-1 sm:px-6 min-[901px]:grid-cols-[1.05fr_0.95fr] lg:px-10">
        <div>
          <div className="mb-[22px] inline-flex items-center gap-2 font-mono text-[0.72rem] font-bold uppercase tracking-[0.18em]">
            <span className="h-2 w-2 animate-live rounded-full bg-marker" />
            AI manga colorizer · live
          </div>

          <h1 className="font-display text-display-hero font-black uppercase text-ink">
            <span className="block overflow-hidden">
              <span
                ref={(el) => {
                  linesRef.current[0] = el;
                }}
                className="block"
              >
                Ink goes in.
              </span>
            </span>
            <span className="block overflow-hidden">
              <span
                ref={(el) => {
                  linesRef.current[1] = el;
                }}
                className="block text-volt"
              >
                Color comes
              </span>
            </span>
            <span className="block overflow-hidden">
              <span
                ref={(el) => {
                  linesRef.current[2] = el;
                }}
                className="block text-transparent [-webkit-text-stroke:2.5px_var(--ink)] [paint-order:stroke]"
              >
                out.
              </span>
            </span>
          </h1>

          <p className="mt-[26px] max-w-[44ch] text-body-lg leading-[1.55] text-ink-soft">
            Real-time AI middleware that colorizes black-and-white manga the instant you turn the
            page. No render queue you stare at. Color arrives in a blink.
          </p>

          <div className="mt-[30px] flex flex-wrap items-center gap-3.5">
            <Link href="/auth">
              <Button>
                Get started <span aria-hidden>→</span>
              </Button>
            </Link>
            <Link href="/browse">
              <Button variant="ghost">Browse the catalog</Button>
            </Link>
          </div>

          <div className="mt-[38px] flex flex-wrap border-brut border-ink bg-paper shadow-brut max-[720px]:flex-wrap">
            {STATS.map((stat, i) => (
              <div
                key={stat.label}
                className={`flex-1 border-ink px-[18px] py-4 max-[720px]:flex-[1_1_40%] ${i < STATS.length - 1 ? 'border-r-brut' : ''} max-[720px]:border-b-brut`}
              >
                <b className="block font-display text-[clamp(1.5rem,3vw,2rem)] font-black leading-none">
                  {stat.value}
                  {stat.unit && <small className="text-[0.5em]">{stat.unit}</small>}
                </b>
                <span className="font-mono text-[0.68rem] uppercase tracking-[0.1em] text-ink-mute">
                  {stat.label}
                </span>
              </div>
            ))}
          </div>
        </div>

        <ColorizeDemo />
      </div>
    </section>
  );
}
