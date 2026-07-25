'use client';

import { useQuery } from '@tanstack/react-query';
import Image from 'next/image';
import Link from 'next/link';

import { PanelArt, themeIndexForId } from '@/components/shared/PanelArt';
import { Badge, Button, Skeleton } from '@/components/ui';
import { fetchMangaById } from '@/lib/api';

export interface MangaDetailViewProps {
  id: string;
}

/**
 * Manga detail (`/browse/[id]`) — design.md v4 §7.3 metadata, F-5.6. Split
 * out from `page.tsx` because Next.js 16 makes dynamic route `params` a
 * Promise; a plain client-component page can't unwrap it without React's
 * `use()` hook, which isn't available on the React 18.3 this project is
 * pinned to. The page itself is a thin async Server Component that awaits
 * `params` and hands the resolved `id` down as a normal prop.
 */
export function MangaDetailView({ id }: MangaDetailViewProps) {
  const { data: manga, isLoading } = useQuery({
    queryKey: ['manga', id],
    queryFn: () => fetchMangaById(id),
  });

  if (isLoading) {
    return (
      <div className="grid gap-8 sm:grid-cols-[240px_1fr]">
        <Skeleton className="aspect-[3/4] w-full" />
        <div className="flex flex-col gap-3">
          <Skeleton height="1rem" className="w-24" />
          <Skeleton height="2.5rem" className="w-2/3" />
          <Skeleton height="1.5rem" className="w-40" />
          <Skeleton height="4rem" className="w-full" />
        </div>
      </div>
    );
  }

  if (!manga) {
    return (
      <div>
        <p className="text-ink-soft">Couldn&rsquo;t find that series.</p>
        <Link href="/browse" className="mt-4 inline-block font-mono text-sm text-volt">
          ← Back to Browse
        </Link>
      </div>
    );
  }

  return (
    <div className="grid gap-8 sm:grid-cols-[240px_1fr]">
      <div className="relative aspect-[3/4] overflow-hidden border-brut border-ink shadow-brut">
        {manga.coverUrl ? (
          <Image
            src={manga.coverUrl}
            alt={manga.title}
            fill
            sizes="240px"
            className="object-cover"
            priority
          />
        ) : (
          <PanelArt themeIndex={themeIndexForId(manga.id)} />
        )}
      </div>

      <div>
        <Link href="/browse" className="font-mono text-[0.8rem] text-volt">
          ← Back to Browse
        </Link>
        <h1 className="mt-2 font-display text-display-lg font-black uppercase">{manga.title}</h1>

        <div className="mt-3.5 flex flex-wrap items-center gap-2">
          <Badge tone={manga.dnaReady ? 'ready' : 'bw'}>{manga.dnaReady ? 'Ready' : 'B&W'}</Badge>
          <Badge tone="neutral" className="capitalize">
            {manga.status}
          </Badge>
          {manga.episodeCount != null && (
            <Badge tone="neutral">{manga.episodeCount} chapters</Badge>
          )}
        </div>

        {manga.synopsis && <p className="mt-6 max-w-prose text-ink-soft">{manga.synopsis}</p>}

        {manga.firstChapter != null ? (
          <Link href={`/read/${manga.id}/${manga.firstChapter}`}>
            <Button className="mt-8">Start reading →</Button>
          </Link>
        ) : (
          <Button className="mt-8" disabled>
            No readable chapters
          </Button>
        )}
      </div>
    </div>
  );
}
