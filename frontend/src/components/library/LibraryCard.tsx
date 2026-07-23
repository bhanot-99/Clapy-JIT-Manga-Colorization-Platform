'use client';

import Link from 'next/link';
import { useState } from 'react';

import { PanelArt, themeIndexForId } from '@/components/shared/PanelArt';
import { Badge, Card, Toggle } from '@/components/ui';
import type { ColorizationMode } from '@/types/api';
import type { MockLibraryEntry } from '@/lib/mock-data';

const READING_MODE_OPTIONS = [
  { value: 'auto' as const, label: 'Colorized' },
  { value: 'bw' as const, label: 'Simple' },
];

export interface LibraryCardProps {
  entry: MockLibraryEntry;
}

const STATUS_LABEL: Record<MockLibraryEntry['status'], string> = {
  ready: 'Ready',
  live: 'Colorizing',
  bw: 'B&W',
};

/**
 * Colorized thumbnail + progress + status pill + reading-mode toggle —
 * design.md v4 §7.5. The toggle is local-only for now (writes nowhere) since
 * `reading_status.colorization_mode` persistence is Phase 8's real backend
 * wiring; this establishes the exact control Phase 8 hooks up.
 */
export function LibraryCard({ entry }: LibraryCardProps) {
  const [mode, setMode] = useState<ColorizationMode>('auto');
  const pct = Math.round((entry.page / entry.totalPages) * 100);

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
            Ch. {entry.chapter} · p. {entry.page}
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
                value={mode}
                onChange={setMode}
              />
            </div>
          </div>
        </div>
      </Link>
    </Card>
  );
}
