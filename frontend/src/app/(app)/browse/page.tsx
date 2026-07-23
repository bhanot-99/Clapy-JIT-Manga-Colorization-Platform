'use client';

import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import { useState } from 'react';

import { MangaCard, MangaCardSkeleton } from '@/components/browse/MangaCard';
import { SearchBar } from '@/components/browse/SearchBar';
import { ScrollReveal } from '@/components/shared/ScrollReveal';
import { Chip } from '@/components/ui';
import { fetchMangaCatalog } from '@/lib/api';
import type { Manga } from '@/types/api';

const SKELETON_COUNT = 12;

type Filter = 'all' | 'ready' | 'bw' | 'new';

const FILTERS: { value: Filter; label: string }[] = [
  { value: 'all', label: 'All' },
  { value: 'ready', label: 'Ready ⚡' },
  { value: 'bw', label: 'B&W' },
  { value: 'new', label: 'New' },
];

function matchesFilter(manga: Manga, filter: Filter): boolean {
  if (filter === 'all') return true;
  if (filter === 'ready') return manga.dnaReady;
  if (filter === 'bw') return !manga.dnaReady;
  return manga.status === 'upcoming';
}

/**
 * Browse (`/browse`) — design.md v4 §8.3. Client-fetched via TanStack Query
 * rather than a server component: `lib/api.ts` reads the bearer token from
 * `useAuthStore`, a client-only store, and Server Components in the App
 * Router share one module instance across every user's request on a given
 * server process — reading a client store there would leak state across
 * users. Revisit once there's a real cookie/header-based server-side auth
 * reader (see proxy.ts's own cookie-only check for the same reason).
 *
 * Filter chips are a 2-state colorization split (`dnaReady`) plus `status`,
 * not a fabricated genre taxonomy — design.md v4 §11.
 */
export default function BrowsePage() {
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState<Filter>('all');
  const { data: manga, isLoading } = useQuery({
    queryKey: ['manga-catalog', query],
    queryFn: () => fetchMangaCatalog(query),
  });

  const filtered = manga?.filter((series) => matchesFilter(series, filter));

  return (
    <div>
      <div className="mb-3.5 font-mono text-[0.72rem] font-bold uppercase tracking-[0.18em]">
        § Browse · /browse
      </div>
      <h1 className="mb-[26px] font-display text-display-lg font-black uppercase">
        The <span className="text-volt">catalog.</span>
      </h1>

      <SearchBar onSearch={setQuery} />

      <div className="mb-8 mt-[22px] flex flex-wrap gap-2.5">
        {FILTERS.map(({ value, label }) => (
          <Chip key={value} active={filter === value} onClick={() => setFilter(value)}>
            {label}
          </Chip>
        ))}
      </div>

      {isLoading ? (
        <div className="grid grid-cols-[repeat(auto-fill,minmax(210px,1fr))] gap-[clamp(16px,2vw,22px)]">
          {Array.from({ length: SKELETON_COUNT }, (_, index) => (
            <MangaCardSkeleton key={index} />
          ))}
        </div>
      ) : (
        <ScrollReveal
          stagger
          className="grid grid-cols-[repeat(auto-fill,minmax(210px,1fr))] gap-[clamp(16px,2vw,22px)]"
        >
          {filtered?.map((series) => (
            <Link key={series.id} href={`/browse/${series.id}`}>
              <MangaCard manga={series} />
            </Link>
          ))}
        </ScrollReveal>
      )}

      {!isLoading && filtered?.length === 0 && (
        <div className="py-16 text-center">
          <p className="font-display text-2xl font-black uppercase text-ink-mute">No hits.</p>
          <p className="mt-2.5 font-mono text-[0.8rem] uppercase tracking-[0.05em] text-ink-mute">
            Try another title or clear the filters.
          </p>
        </div>
      )}
    </div>
  );
}
