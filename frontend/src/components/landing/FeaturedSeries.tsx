'use client';

import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';

import { MangaCard } from '@/components/browse/MangaCard';
import { Spinner } from '@/components/ui';
import { fetchFeaturedManga } from '@/lib/api';

/**
 * Featured series preview (design.md §8.1) — public, unauthenticated. Per
 * F-5.9, tapping a card prompts sign-in rather than opening the manga.
 */
export function FeaturedSeries() {
  const { data: manga, isLoading } = useQuery({
    queryKey: ['featured-manga'],
    queryFn: fetchFeaturedManga,
  });

  return (
    <section className="mx-auto max-w-6xl px-4 py-24 sm:px-6 lg:px-8">
      <h2 className="text-4xl font-semibold">Featured series</h2>

      {isLoading ? (
        <div className="mt-12 flex justify-center">
          <Spinner label="Loading featured series" />
        </div>
      ) : (
        <div className="mt-12 grid gap-6 sm:grid-cols-3">
          {manga?.map((series) => (
            <Link key={series.id} href="/auth">
              <MangaCard manga={series} />
            </Link>
          ))}
        </div>
      )}
    </section>
  );
}
