'use client';

import { useEffect, useRef } from 'react';
import type { ReactNode } from 'react';

import { prefersReducedMotion } from '@/lib/motion';

export interface ScrollRevealProps {
  children: ReactNode;
  className?: string;
  /** Animate this element's direct children with a stagger instead of the element itself. */
  stagger?: boolean;
}

/**
 * design.md v4 §5.3 — GSAP `ScrollTrigger`-driven fade/rise, `toggleActions:
 * 'play none none none'` (plays once, never reverses). Content renders fully
 * visible by default; the reveal only ever *adds* a from-state once GSAP has
 * loaded, so a slow/failed script never leaves anything hidden (design.md
 * §5.5).
 */
export function ScrollReveal({ children, className, stagger = false }: ScrollRevealProps) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (prefersReducedMotion() || !ref.current) return;
    let ctx: { revert: () => void } | undefined;
    let cancelled = false;

    Promise.all([import('gsap'), import('gsap/ScrollTrigger')]).then(
      ([{ gsap }, { ScrollTrigger }]) => {
        if (cancelled || !ref.current) return;
        gsap.registerPlugin(ScrollTrigger);
        ctx = gsap.context(() => {
          const targets = stagger ? gsap.utils.toArray(ref.current!.children) : ref.current;
          gsap.fromTo(
            targets as gsap.TweenTarget,
            { opacity: 0, y: 34 },
            {
              opacity: 1,
              y: 0,
              duration: 0.7,
              ease: 'power3.out',
              stagger: stagger ? 0.06 : 0,
              scrollTrigger: {
                trigger: ref.current,
                start: 'top 88%',
                toggleActions: 'play none none none',
              },
            },
          );
        }, ref);
      },
    );

    return () => {
      cancelled = true;
      ctx?.revert();
    };
  }, [stagger]);

  return (
    <div ref={ref} className={className}>
      {children}
    </div>
  );
}
