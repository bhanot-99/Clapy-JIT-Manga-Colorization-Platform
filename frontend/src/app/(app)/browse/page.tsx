'use client';

import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import { useState } from 'react';

import { MangaCard, MangaCardSkeleton } from '@/components/browse/MangaCard';
import { SearchBar } from '@/components/browse/SearchBar';
import { ScrollReveal } from '@/components/shared/ScrollReveal';
import { fetchMangaCatalog } from '@/lib/api';

const SKELETON_COUNT = 12;

/**
 * Browse (`/browse`) — design.md v4 §8.3, now backed by a real live
 * MangaDex popular-titles listing (P9.6/P9.7), public even to guests
 * (F-5.6's exit criterion — reading is what still requires sign-in).
 *
 * The old Ready/B&W/New filter chips are gone: they read `dnaReady`/
 * `status === 'upcoming'`, both mock-catalog artifacts with no real
 * backing data now (every freshly-viewed MangaDex title starts with no
 * DNA extracted, and MangaDex has no "upcoming" concept). The
 * Colorized/All toggle this phase's Goal explicitly defers is the real
 * follow-on for this — not rebuilt here. Search (MangaDex title search)
 * stays, since it's real.
 *
 * Client-fetched via TanStack Query rather than a server component:
 * `lib/api.ts` reads the bearer token from `useAuthStore`, a client-only
 * store, and Server Components in the App Router share one module instance
 * across every user's request on a given server process — reading a client
 * store there would leak state across users.
 */
export default function BrowsePage() {
  const [query, setQuery] = useState('');
  const { data: manga, isLoading } = useQuery({
    queryKey: ['manga-catalog', query],
    queryFn: () => fetchMangaCatalog(query),
  });

  return (
    <div>
      <div className="mb-3.5 font-mono text-[0.72rem] font-bold uppercase tracking-[0.18em]">
        § Browse · /browse
      </div>
      <h1 className="mb-[26px] font-display text-display-lg font-black uppercase">
        The <span className="text-volt">catalog.</span>
      </h1>

      <SearchBar onSearch={setQuery} />

      {isLoading ? (
        <div className="mt-8 grid grid-cols-[repeat(auto-fill,minmax(210px,1fr))] gap-[clamp(16px,2vw,22px)]">
          {Array.from({ length: SKELETON_COUNT }, (_, index) => (
            <MangaCardSkeleton key={index} />
          ))}
        </div>
      ) : (
        <ScrollReveal
          stagger
          className="mt-8 grid grid-cols-[repeat(auto-fill,minmax(210px,1fr))] gap-[clamp(16px,2vw,22px)]"
        >
          {manga?.map((series) => (
            <Link key={series.id} href={`/browse/${series.id}`}>
              <MangaCard manga={series} />
            </Link>
          ))}
        </ScrollReveal>
      )}

      {!isLoading && manga?.length === 0 && (
        <div className="py-16 text-center">
          <p className="font-display text-2xl font-black uppercase text-ink-mute">No hits.</p>
          <p className="mt-2.5 font-mono text-[0.8rem] uppercase tracking-[0.05em] text-ink-mute">
            Try another title.
          </p>
        </div>
      )}
    </div>
  );
}
