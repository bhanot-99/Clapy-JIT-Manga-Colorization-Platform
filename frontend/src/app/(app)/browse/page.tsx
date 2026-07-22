'use client';

import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import { useState } from 'react';

import { MangaCard, MangaCardSkeleton } from '@/components/browse/MangaCard';
import { SearchBar } from '@/components/browse/SearchBar';
import { fetchMangaCatalog } from '@/lib/api';

const SKELETON_COUNT = 12;

/**
 * Browse (`/browse`) — design.md §8.4. Client-fetched via TanStack Query
 * rather than a server component: `lib/api.ts` reads the bearer token from
 * `useAuthStore`, a client-only store, and Server Components in the App
 * Router share one module instance across every user's request on a given
 * server process — reading a client store there would leak state across
 * users. Revisit once there's a real cookie/header-based server-side auth
 * reader (see middleware.ts's own cookie-only check for the same reason).
 */
export default function BrowsePage() {
  const [query, setQuery] = useState('');
  const { data: manga, isLoading } = useQuery({
    queryKey: ['manga-catalog', query],
    queryFn: () => fetchMangaCatalog(query),
  });

  return (
    <div>
      <h1 className="font-display text-display-lg font-semibold">Browse</h1>

      <div className="mt-6 max-w-sm">
        <SearchBar onSearch={setQuery} />
      </div>

      <div className="mt-8 grid grid-cols-2 gap-4 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6">
        {isLoading
          ? Array.from({ length: SKELETON_COUNT }, (_, index) => <MangaCardSkeleton key={index} />)
          : manga?.map((series) => (
              <Link key={series.id} href={`/browse/${series.id}`}>
                <MangaCard manga={series} />
              </Link>
            ))}
      </div>

      {!isLoading && manga?.length === 0 && (
        <p className="mt-12 text-center text-body text-ink-500">No series match “{query}”.</p>
      )}
    </div>
  );
}
