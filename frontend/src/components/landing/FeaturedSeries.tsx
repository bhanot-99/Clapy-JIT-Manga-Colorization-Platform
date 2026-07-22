'use client';

import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import { useEffect, useRef } from 'react';

import { Badge, Card, Spinner } from '@/components/ui';
import { fetchFeaturedManga } from '@/lib/api';
import { EASE_DECEL, prefersReducedMotion, registerGsap } from '@/lib/motion';

/**
 * Featured series preview (design.md §8.1) — public, unauthenticated. Per
 * F-5.9, tapping a card prompts sign-in rather than opening the manga, since
 * reading any chapter requires an account and Browse/manga-detail land in
 * later Phase 7 steps (7.13/7.14), out of scope here.
 */
export function FeaturedSeries() {
  const gridRef = useRef<HTMLDivElement>(null);
  const { data: manga, isLoading } = useQuery({
    queryKey: ['featured-manga'],
    queryFn: fetchFeaturedManga,
  });

  useEffect(() => {
    if (prefersReducedMotion() || !gridRef.current || !manga?.length) return;

    const gsap = registerGsap();
    const cards = gridRef.current.querySelectorAll('[data-manga-card]');
    const tween = gsap.from(cards, {
      opacity: 0,
      y: 30,
      stagger: 0.1,
      duration: 0.5,
      ease: EASE_DECEL,
      scrollTrigger: {
        trigger: gridRef.current,
        start: 'top 85%',
        toggleActions: 'play none none reverse',
      },
    });

    return () => {
      tween.scrollTrigger?.kill();
      tween.kill();
    };
  }, [manga]);

  return (
    <section className="mx-auto max-w-[1280px] px-4 py-24 sm:px-6 lg:px-8">
      <h2 className="font-display text-display-lg font-semibold">Featured series</h2>

      {isLoading ? (
        <div className="mt-12 flex justify-center">
          <Spinner label="Loading featured series" />
        </div>
      ) : (
        <div ref={gridRef} className="mt-12 grid gap-6 sm:grid-cols-3">
          {manga?.map((series) => (
            <Link key={series.id} href="/auth">
              <Card data-manga-card interactive>
                <Badge tone={series.dnaReady ? 'success' : 'neutral'}>
                  {series.dnaReady ? 'Colorized' : 'B&W'}
                </Badge>
                <h3 className="mt-3 font-display text-display-sm font-semibold">{series.title}</h3>
                <p className="mt-2 line-clamp-2 text-body-sm text-ink-700">{series.synopsis}</p>
              </Card>
            </Link>
          ))}
        </div>
      )}
    </section>
  );
}
