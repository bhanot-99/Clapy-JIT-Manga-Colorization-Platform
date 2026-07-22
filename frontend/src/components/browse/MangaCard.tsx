import Image from 'next/image';

import { Badge, Card, Skeleton } from '@/components/ui';
import type { Manga } from '@/types/api';

export interface MangaCardProps {
  manga: Manga;
}

/**
 * Cover/title/episode-count/status — design.md §7.3. Presentational only:
 * callers wrap it in whatever `<Link>` fits their context (the Landing
 * preview links to `/auth`; Browse links to `/browse/[id]`).
 *
 * No mock manga has a `coverUrl` yet, so the cover slot renders a stable
 * gradient placeholder rather than a fabricated image URL. The `next/image`
 * path below is real and lazy-loads by default (F-5.4) — it's just unused
 * until real cover art exists; once a real host is known, add it to
 * `next.config.js`'s `images.remotePatterns` or `next/image` will refuse
 * to load it.
 */
export function MangaCard({ manga }: MangaCardProps) {
  return (
    <Card interactive className="flex h-full flex-col p-3">
      <div className="relative mb-3 aspect-[2/3] overflow-hidden rounded-md bg-gradient-to-br from-accent-soft to-ink-300/40">
        {manga.coverUrl ? (
          <Image
            src={manga.coverUrl}
            alt={`${manga.title} cover`}
            fill
            sizes="(min-width: 1280px) 16vw, (min-width: 768px) 20vw, 33vw"
            className="object-cover"
          />
        ) : (
          <span className="absolute inset-0 flex items-center justify-center p-3 text-center font-display text-body-sm font-semibold text-ink-700">
            {manga.title}
          </span>
        )}
      </div>
      <h3 className="line-clamp-1 font-display text-body font-semibold">{manga.title}</h3>
      <div className="mt-1 flex items-center gap-2 text-body-sm text-ink-500">
        {manga.episodeCount != null && <span>{manga.episodeCount} ch</span>}
        <Badge tone={manga.dnaReady ? 'success' : 'neutral'}>
          {manga.dnaReady ? 'Colorized' : 'B&W'}
        </Badge>
      </div>
    </Card>
  );
}

/** Loading placeholder matching MangaCard's shape — design.md §5.3/§7.1. */
export function MangaCardSkeleton() {
  return (
    <Card className="flex h-full flex-col p-3">
      <Skeleton rounded="md" className="mb-3 aspect-[2/3] w-full" />
      <Skeleton height="1rem" className="w-3/4" />
      <Skeleton height="0.875rem" className="mt-2 w-1/2" />
    </Card>
  );
}
