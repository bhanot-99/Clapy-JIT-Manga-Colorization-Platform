'use client';

import Lenis from 'lenis';
import { useEffect } from 'react';
import type { ReactNode } from 'react';

import { registerGsap, ScrollTrigger } from '@/lib/motion';

/**
 * Inertial smooth-scroll for marketing pages only (design.md §5.5) — mount
 * this around Landing (`/`) and Auth (`/auth`) content specifically, never
 * in the root layout, so Browse/Library/Reader/Profile (Phase 8+) keep
 * native scroll behavior per §5.1–5.4.
 */
export function SmoothScrollProvider({ children }: { children: ReactNode }) {
  useEffect(() => {
    const prefersReduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (prefersReduced) return;

    const gsap = registerGsap();
    const lenis = new Lenis({ autoRaf: false });

    lenis.on('scroll', ScrollTrigger.update);

    const tick = (time: number) => lenis.raf(time * 1000);
    gsap.ticker.add(tick);
    gsap.ticker.lagSmoothing(0);

    return () => {
      gsap.ticker.remove(tick);
      lenis.destroy();
    };
  }, []);

  return <>{children}</>;
}
