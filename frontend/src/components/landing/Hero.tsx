'use client';

import Link from 'next/link';
import { useEffect, useRef } from 'react';

import { Button } from '@/components/ui';
import { EASE_DECEL, prefersReducedMotion, registerGsap, SplitText } from '@/lib/motion';

import { WebGLBackground } from './WebGLBackground';

const HEADLINE = 'Color arrives in a blink.';

/**
 * Landing hero (design.md §8.1). Headline splits into characters and staggers
 * in via GSAP; subtext/CTA follow in the same timeline. Fully skipped under
 * reduced-motion — the headline renders as plain, fully-visible text instead
 * of being masked by an animation that will never run.
 */
export function Hero() {
  const headlineRef = useRef<HTMLHeadingElement>(null);
  const subtextRef = useRef<HTMLParagraphElement>(null);
  const ctaRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (prefersReducedMotion() || !headlineRef.current) return;

    const gsap = registerGsap();
    const split = new SplitText(headlineRef.current, { type: 'chars' });

    const timeline = gsap.timeline();
    timeline
      .from(split.chars, {
        opacity: 0,
        yPercent: 100,
        stagger: 0.02,
        duration: 0.6,
        ease: EASE_DECEL,
      })
      .from(subtextRef.current, { opacity: 0, y: 12, duration: 0.5, ease: EASE_DECEL }, '-=0.3')
      .from(ctaRef.current, { opacity: 0, y: 12, duration: 0.5, ease: EASE_DECEL }, '-=0.3');

    return () => {
      timeline.kill();
      split.revert();
    };
  }, []);

  return (
    <section className="relative flex min-h-[90dvh] items-center justify-center overflow-hidden px-4 sm:px-6 lg:px-8">
      <WebGLBackground />
      <div className="mx-auto max-w-3xl text-center">
        <p className="mb-4 font-mono text-caption uppercase tracking-widest text-accent">
          Neural Palette
        </p>
        <h1 ref={headlineRef} className="font-display text-display-2xl font-bold leading-tight">
          {HEADLINE}
        </h1>
        <p ref={subtextRef} className="mx-auto mt-6 max-w-prose text-body-lg text-ink-700">
          A stateless AI middleware that colorizes black-and-white manga in real time. Be a
          calculator, not a hard drive.
        </p>
        <div ref={ctaRef} className="mt-10">
          <Link href="/auth">
            <Button size="lg">Get started →</Button>
          </Link>
        </div>
      </div>
    </section>
  );
}
