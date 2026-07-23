export interface LookaheadIndicatorProps {
  /** No next chapter to look ahead to. */
  hasNextChapter: boolean;
  /** `chapterPagesResponse.nextChapterReady` (P8.7) — every page of the next chapter is already cached. */
  ready: boolean;
}

/**
 * Dashed-border "next chapter ready" pill — design.md v4 §7.2. Reflects the
 * real `LookaheadEngine` state (F-1.4/F-5.5), not a hardcoded claim — the
 * reader router triggers `LookaheadEngine.trigger()` on every chapter open
 * and reports back whether the immediate next chapter has actually
 * finished colorizing yet.
 */
export function LookaheadIndicator({ hasNextChapter, ready }: LookaheadIndicatorProps) {
  if (!hasNextChapter) return null;

  return (
    <div className="mt-5 flex items-center gap-2.5 border-brut border-dashed border-ink px-4 py-3 font-mono text-[0.76rem] uppercase tracking-[0.05em] text-ink-soft">
      <span className={ready ? 'text-cyan' : 'text-ink-mute'} aria-hidden>
        {ready ? '⚡' : '…'}
      </span>
      {ready
        ? 'Next chapter is already colorized & ready.'
        : 'Next chapter is colorizing in the background.'}
    </div>
  );
}
