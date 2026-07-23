import Link from 'next/link';

import { Toggle } from '@/components/ui';
import type { ColorizationMode } from '@/types/api';

const READING_MODE_OPTIONS = [
  { value: 'auto' as const, label: 'Colorized' },
  { value: 'bw' as const, label: 'Simple' },
];

export interface ReaderChromeProps {
  mangaId: string;
  mangaTitle: string;
  chapter: string;
  totalChapters: number;
  mode: ColorizationMode;
  onModeChange: (mode: ColorizationMode) => void;
}

/** Sticky reader top bar — design.md v4 §7.2. Sits below the global Header + Ticker. */
export function ReaderChrome({
  mangaId,
  mangaTitle,
  chapter,
  totalChapters,
  mode,
  onModeChange,
}: ReaderChromeProps) {
  return (
    <div className="sticky top-[66px] z-40 flex flex-wrap items-center gap-3.5 border-b-brut border-ink bg-bone py-3">
      <Link
        href={`/browse/${mangaId}`}
        className="inline-flex items-center gap-2 border-brut border-ink bg-paper px-3.5 py-[9px] font-mono text-[0.78rem] font-bold uppercase tracking-[0.04em] shadow-brut-sm transition-transform duration-fast ease-brut hover:-translate-x-0.5 hover:-translate-y-0.5 hover:shadow-brut-sm-hover"
      >
        <span aria-hidden>←</span> {mangaTitle}
      </Link>
      <span className="font-mono text-[0.78rem] font-bold uppercase tracking-[0.04em]">
        Chapter {chapter} / {totalChapters}
      </span>
      <div className="ml-auto">
        <Toggle
          aria-label="Reading mode"
          options={READING_MODE_OPTIONS}
          value={mode}
          onChange={onModeChange}
        />
      </div>
    </div>
  );
}
