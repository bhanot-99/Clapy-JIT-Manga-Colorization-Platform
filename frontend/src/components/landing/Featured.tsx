'use client';

import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';

import { MangaCard, MangaCardSkeleton } from '@/components/browse/MangaCard';
import { ScrollReveal } from '@/components/shared/ScrollReveal';
import { fetchMangaCatalog } from '@/lib/api';

const FEATURED_COUNT = 6;

/**
 * Landing "Featured" section — design.md v4 §8.1's "Featured (cards,
 * hover-to-color)" beat, missing from the P7 build (Hero/Statement/How-it-
 * works/Footer only). Real MangaDex popular titles (P9.6), same
 * `MangaCard` Browse itself uses — its hover state already IS the
 * "hover-to-color" interaction the spec calls for (design.md v4 §7.3), so
 * this section is a thin, real-data wrapper rather than new UI.
 *
 * Client-fetched via TanStack Query for the same reason Browse is
 * (`app/(app)/browse/page.tsx`'s docstring): a Server Component here would
 * share one module instance across every visitor on a given server
 * process, which is fine for this public, unauthenticated call, but
 * keeping the fetch pattern identical to Browse avoids two different ways
 * of calling the same endpoint.
 */
export function Featured() {
  const { data: manga, isLoading } = useQuery({
    queryKey: ['manga-catalog', ''],
    queryFn: () => fetchMangaCatalog(),
  });

  const featured = manga?.slice(0, FEATURED_COUNT);

  return (
    <div className="mx-auto max-w-[1320px] px-4 py-section sm:px-6 lg:px-10">
      <div className="mb-block flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="mb-3.5 font-mono text-[0.72rem] font-bold uppercase tracking-[0.18em]">
            § Featured
          </div>
          <h2 className="font-display text-display-lg font-black uppercase">
            Live on the <span className="text-volt">catalog.</span>
          </h2>
        </div>
        <Link
          href="/browse"
          className="font-mono text-[0.78rem] font-bold uppercase tracking-[0.08em] underline decoration-2 underline-offset-4 hover:text-volt"
        >
          Browse all →
        </Link>
      </div>

      {isLoading ? (
        <div className="grid grid-cols-[repeat(auto-fill,minmax(210px,1fr))] gap-[clamp(16px,2vw,22px)]">
          {Array.from({ length: FEATURED_COUNT }, (_, index) => (
            <MangaCardSkeleton key={index} />
          ))}
        </div>
      ) : (
        <ScrollReveal
          stagger
          className="grid grid-cols-[repeat(auto-fill,minmax(210px,1fr))] gap-[clamp(16px,2vw,22px)]"
        >
          {featured?.map((series) => (
            <Link key={series.id} href={`/browse/${series.id}`}>
              <MangaCard manga={series} />
            </Link>
          ))}
        </ScrollReveal>
      )}
    </div>
  );
}
