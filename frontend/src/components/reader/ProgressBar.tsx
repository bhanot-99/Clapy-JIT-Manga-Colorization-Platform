import { Button } from '@/components/ui';

export interface ProgressBarProps {
  page: number;
  total: number;
  onPrev: () => void;
  onNext: () => void;
  /** Caller-controlled — P8.10's chapter-to-chapter nav means a chapter
   * boundary isn't necessarily a dead end, so `page<=1`/`page>=total`
   * alone can't decide this anymore. */
  prevDisabled: boolean;
  nextDisabled: boolean;
  /** Label swaps to "Prev/Next chapter" at a chapter boundary, so the
   * control doesn't silently change what clicking it does. */
  prevCrossesChapter: boolean;
  nextCrossesChapter: boolean;
}

/** Prev/next nav flanked by split progress fills — design.md v4 §7.2. */
export function ProgressBar({
  page,
  total,
  onPrev,
  onNext,
  prevDisabled,
  nextDisabled,
  prevCrossesChapter,
  nextCrossesChapter,
}: ProgressBarProps) {
  const pct = Math.min(100, (page / total) * 100);
  return (
    <div className="mt-5 flex items-center gap-3.5">
      <Button size="sm" variant="ghost" onClick={onPrev} disabled={prevDisabled}>
        ← {prevCrossesChapter ? 'Prev chapter' : 'Prev'}
      </Button>
      <div className="relative mx-1 h-[10px] flex-1 overflow-hidden border-[2.5px] border-ink bg-paper">
        <div
          className="absolute inset-y-0 left-0 bg-volt transition-[width] duration-300 ease-brut"
          style={{ width: `${pct}%` }}
        />
      </div>
      <span className="whitespace-nowrap font-mono text-[0.76rem]">
        {String(page).padStart(2, '0')} / {total}
      </span>
      <div className="relative mx-1 h-[10px] flex-1 overflow-hidden border-[2.5px] border-ink bg-paper">
        <div
          className="absolute inset-y-0 left-0 bg-volt transition-[width] duration-300 ease-brut"
          style={{ width: `${pct}%` }}
        />
      </div>
      <Button size="sm" onClick={onNext} disabled={nextDisabled}>
        {nextCrossesChapter ? 'Next chapter' : 'Next'} →
      </Button>
    </div>
  );
}
