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
        <p className="text-body text-ink-700">Couldn’t find that series.</p>
        <Link href="/browse" className="mt-4 inline-block text-body-sm text-accent">
          ← Back to Browse
        </Link>
      </div>
    );
  }

  return (
    <div className="grid gap-8 sm:grid-cols-[240px_1fr]">
      <div className="flex aspect-[2/3] items-center justify-center rounded-lg bg-gradient-to-br from-accent-soft to-ink-300/40 p-4 text-center">
        <span className="font-display text-display-sm font-semibold text-ink-700">
          {manga.title}
        </span>
      </div>

      <div>
        <Link href="/browse" className="text-body-sm text-accent">
          ← Back to Browse
        </Link>
        <h1 className="mt-2 font-display text-display-lg font-bold">{manga.title}</h1>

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
          <p className="mt-6 max-w-prose text-body text-ink-700">{manga.synopsis}</p>
        )}

        <Button size="lg" className="mt-8" disabled title="The reader arrives in Phase 8">
          Start reading
        </Button>
      </div>
    </div>
  );
}
