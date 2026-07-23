import { PanelArt, themeIndexForId } from '@/components/shared/PanelArt';
import { Badge, Card, Skeleton } from '@/components/ui';
import type { Manga } from '@/types/api';

export interface MangaCardProps {
  manga: Manga;
}

/**
 * Cover/title/episode-count/status — design.md v4 §7.3. A B&W titled cover
 * that flips to colorized `<PanelArt>` on hover (`.sat` opacity 0→1) — the
 * whole point of the interaction is making a colorized panel read as
 * "finished" the instant a visitor's cursor lands on it. Presentational
 * only: callers wrap it in whatever `<Link>` fits their context (the
 * Landing preview links to `/auth`; Browse links to `/browse/[id]`).
 */
export function MangaCard({ manga }: MangaCardProps) {
  const themeIndex = themeIndexForId(manga.id);

  return (
    <Card interactive className="group flex h-full flex-col p-3">
      <div className="relative mb-3 aspect-[3/4] overflow-hidden border-b-brut border-ink bg-[#111]">
        <div className="absolute inset-0 grid place-items-center p-3.5 text-center">
          <div
            className="pointer-events-none absolute inset-0 opacity-20 mix-blend-overlay"
            style={{
              backgroundImage: 'radial-gradient(rgba(255,255,255,.5) 1.4px, transparent 1.5px)',
              backgroundSize: '9px 9px',
            }}
            aria-hidden
          />
          <span className="relative z-[2] font-display text-2xl font-black uppercase leading-[0.95] tracking-[-0.02em] text-white [text-shadow:2px_2px_0_rgba(0,0,0,.5)]">
            {manga.title}
          </span>
        </div>
        <div className="absolute inset-0 opacity-0 transition-opacity duration-[350ms] ease-brut group-hover:opacity-100">
          <PanelArt themeIndex={themeIndex} />
        </div>
      </div>
      <h3 className="line-clamp-1 font-display text-card-title font-extrabold">{manga.title}</h3>
      <div className="mt-2 flex items-center justify-between">
        {manga.episodeCount != null && (
          <span className="font-mono text-[0.68rem] uppercase tracking-[0.05em] text-ink-mute">
            {manga.episodeCount} ch
          </span>
        )}
        <Badge tone={manga.dnaReady ? 'ready' : 'bw'}>{manga.dnaReady ? 'Ready' : 'B&W'}</Badge>
      </div>
    </Card>
  );
}

/** Loading placeholder matching MangaCard's shape — design.md v4 §5.3/§7.1. */
export function MangaCardSkeleton() {
  return (
    <Card className="flex h-full flex-col p-3">
      <Skeleton className="mb-3 aspect-[3/4] w-full" />
      <Skeleton height="1rem" className="w-3/4" />
      <Skeleton height="0.875rem" className="mt-2 w-1/2" />
    </Card>
  );
}
