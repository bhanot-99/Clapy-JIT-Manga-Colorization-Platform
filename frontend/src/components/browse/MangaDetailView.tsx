'use client';

import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';

import { Badge, Button, Skeleton } from '@/components/ui';
import { fetchMangaById } from '@/lib/api';

export interface MangaDetailViewProps {
  id: string;
}

/**
 * Manga detail (`/browse/[id]`) — design.md §7.3 metadata, F-5.6. Split out
 * from `page.tsx` because Next.js 16 makes dynamic route `params` a Promise;
 * a plain client-component page can't unwrap it without React's `use()`
 * hook, which isn't available on the React 18.3 this project is pinned to.
 * The page itself is a thin async Server Component that awaits `params`
 * and hands the resolved `id` down as a normal prop.
 */
export function MangaDetailView({ id }: MangaDetailViewProps) {
  const { data: manga, isLoading } = useQuery({
    queryKey: ['manga', id],
    queryFn: () => fetchMangaById(id),
  });

  if (isLoading) {
    return (
      <div className="grid gap-8 sm:grid-cols-[240px_1fr]">
        <Skeleton rounded="lg" className="aspect-[2/3] w-full" />
        <div>
          <Skeleton height="1rem" className="w-24" />
          <Skeleton height="2.5rem" className="mt-3 w-2/3" />
          <Skeleton height="1.5rem" className="mt-4 w-40" />
          <Skeleton height="4rem" className="mt-6 w-full" />
        </div>
      </div>
    );
  }

  if (!manga) {
    return (
      <div>
        <p className="text-gray-700 dark:text-gray-300">Couldn’t find that series.</p>
        <Link href="/browse" className="mt-4 inline-block text-sm text-blue-600">
          ← Back to Browse
        </Link>
      </div>
    );
  }

  return (
    <div className="grid gap-8 sm:grid-cols-[240px_1fr]">
      <div className="flex aspect-[2/3] items-center justify-center rounded-lg bg-gray-100 p-4 text-center dark:bg-gray-800">
        <span className="text-2xl font-semibold text-gray-700 dark:text-gray-300">
          {manga.title}
        </span>
      </div>

      <div>
        <Link href="/browse" className="text-sm text-blue-600">
          ← Back to Browse
        </Link>
        <h1 className="mt-2 text-4xl font-bold">{manga.title}</h1>

        <div className="mt-3 flex flex-wrap items-center gap-2">
          <Badge tone={manga.dnaReady ? 'success' : 'neutral'}>
            {manga.dnaReady ? 'Colorized' : 'B&W'}
          </Badge>
          <Badge tone="neutral" className="capitalize">
            {manga.status}
          </Badge>
          {manga.episodeCount != null && (
            <Badge tone="neutral">{manga.episodeCount} chapters</Badge>
          )}
        </div>

        {manga.synopsis && (
          <p className="mt-6 max-w-prose text-gray-700 dark:text-gray-300">{manga.synopsis}</p>
        )}

        <Button size="lg" className="mt-8" disabled title="The reader arrives in Phase 8">
          Start reading
        </Button>
      </div>
    </div>
  );
}
