'use client';

import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';

import { MangaCard } from '@/components/browse/MangaCard';
import { ScrollReveal } from '@/components/shared/ScrollReveal';
import { Button, Spinner } from '@/components/ui';
import { fetchFeaturedManga } from '@/lib/api';

/**
 * Featured series preview — design.md v4 §8.1. Public, unauthenticated. Per
 * F-5.9, tapping a card prompts sign-in rather than opening the manga.
 */
export function FeaturedSeries() {
  const { data: manga, isLoading } = useQuery({
    queryKey: ['featured-manga'],
    queryFn: fetchFeaturedManga,
  });

  return (
    <div className="mx-auto max-w-[1320px] px-4 pt-[clamp(20px,3vw,40px)] sm:px-6 lg:px-10">
      <div className="mb-[clamp(26px,4vw,44px)] flex flex-wrap items-end justify-between gap-5">
        <div>
          <div className="mb-3.5 font-mono text-[0.72rem] font-bold uppercase tracking-[0.18em]">
            § Featured
          </div>
          <h2 className="font-display text-display-lg font-black uppercase">
            Made to be
            <br />
            <span className="text-volt">seen in color.</span>
          </h2>
        </div>
        <Link href="/browse">
          <Button size="sm">See all {manga?.length ?? ''} →</Button>
        </Link>
      </div>

      {isLoading ? (
        <div className="flex justify-center py-16">
          <Spinner label="Loading featured series" />
        </div>
      ) : (
        <ScrollReveal
          stagger
          className="grid grid-cols-[repeat(auto-fill,minmax(210px,1fr))] gap-[clamp(16px,2vw,22px)]"
        >
          {manga?.map((series) => (
            <Link key={series.id} href="/auth">
              <MangaCard manga={series} />
            </Link>
          ))}
        </ScrollReveal>
      )}

      <p className="mt-[14px] font-mono text-[0.72rem] uppercase tracking-[0.06em] text-ink-mute">
        Preview only — tap any cover to sign in and start reading.
      </p>
    </div>
  );
}
