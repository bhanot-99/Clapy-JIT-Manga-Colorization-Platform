'use client';

import Link from 'next/link';

import { PanelArt, themeIndexForId } from '@/components/shared/PanelArt';
import { Badge, Card, Toggle } from '@/components/ui';
import type { ColorizationMode, LibraryEntry } from '@/types/api';

const READING_MODE_OPTIONS = [
  { value: 'auto' as const, label: 'Colorized' },
  { value: 'bw' as const, label: 'Simple' },
];

export interface LibraryCardProps {
  entry: LibraryEntry;
  onModeChange: (mangaId: string, mode: ColorizationMode) => void;
}

const STATUS_LABEL: Record<Exclude<LibraryEntry['status'], 'plan_to_read'>, string> = {
  ready: 'Ready',
  live: 'Colorizing',
  bw: 'B&W',
};

/**
 * Colorized thumbnail + progress + status pill + reading-mode toggle —
 * design.md v4 §7.5. The toggle writes through to the real
 * `reading_status.colorization_mode` (P8.8/F-5.10) via `onModeChange`,
 * which the `/library` page wires to `saveReadingProgress` — same real
 * write path the reader's own `ReaderChrome` toggle uses.
 *
 * "Plan to read" (P9.9/P9.10, F-5.13) has no chapter/page yet — viewed via
 * Browse, never opened — so there's no progress bar to show; a "Start
 * reading" affordance replaces it, linking to chapter "1" (same
 * entry-point simplification `MangaDetailView`'s own CTA already uses).
 */
export function LibraryCard({ entry, onModeChange }: LibraryCardProps) {
  if (entry.status === 'plan_to_read') {
    return (
      <Card interactive className="flex overflow-hidden p-0">
        <Link href={`/read/${entry.manga.id}/1`} className="flex w-full">
          <div className="w-[104px] flex-shrink-0 border-r-brut border-ink">
            <PanelArt themeIndex={themeIndexForId(entry.manga.id)} className="aspect-[3/4]" />
          </div>
          <div className="flex flex-1 flex-col gap-2.5 p-4">
            <h4 className="font-display text-[1.15rem] font-extrabold leading-none tracking-[-0.01em]">
              {entry.manga.title}
            </h4>
            <div className="font-mono text-[0.72rem] tracking-[0.04em] text-ink-mute">
              Not started yet
            </div>
            <div className="mt-auto flex flex-wrap items-center justify-between gap-2.5">
              <Badge tone="neutral">Plan to read</Badge>
              <span className="font-mono text-[0.78rem] font-bold uppercase tracking-[0.06em] text-volt">
                Start reading →
              </span>
            </div>
          </div>
        </Link>
      </Card>
    );
  }

  // entry.page is a 0-based index (mirrors reading_status.current_page) — +1 for the human-facing label/fill.
  const displayPage = entry.page + 1;
  const pct = Math.round((displayPage / entry.totalPages) * 100);

  return (
    <Card interactive className="flex overflow-hidden p-0">
      <Link href={`/read/${entry.manga.id}/${entry.chapter}`} className="flex w-full">
        <div className="w-[104px] flex-shrink-0 border-r-brut border-ink">
          <PanelArt themeIndex={themeIndexForId(entry.manga.id)} className="aspect-[3/4]" />
        </div>
        <div className="flex flex-1 flex-col gap-2.5 p-4">
          <h4 className="font-display text-[1.15rem] font-extrabold leading-none tracking-[-0.01em]">
            {entry.manga.title}
          </h4>
          <div className="font-mono text-[0.72rem] tracking-[0.04em] text-ink-mute">
            Ch. {entry.chapter} · p. {displayPage}
          </div>
          <div className="h-2 overflow-hidden border-2 border-ink bg-bone">
            <div className="h-full bg-volt" style={{ width: `${pct}%` }} />
          </div>
          <div className="mt-auto flex flex-wrap items-center justify-between gap-2.5">
            <Badge tone={entry.status}>{STATUS_LABEL[entry.status]}</Badge>
            {/* Stops the click before it reaches the card's <Link> — this toggle
                shouldn't also navigate to the reader. */}
            <div onClick={(e) => e.preventDefault()}>
              <Toggle
                aria-label="Reading mode"
                options={READING_MODE_OPTIONS}
                value={entry.colorizationMode === 'manual' ? 'auto' : entry.colorizationMode}
                onChange={(mode) => onModeChange(entry.manga.id, mode)}
              />
            </div>
          </div>
        </div>
      </Link>
    </Card>
  );
}
