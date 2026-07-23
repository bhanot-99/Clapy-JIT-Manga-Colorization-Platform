import { PanelArt, type PanelTheme } from '@/components/shared/PanelArt';

export interface SkeletonPageProps {
  /** Real B&W page URL once resolved, or `null` to fall back to `PanelArt`
   * (mock-data rows / anime with no real MangaDex mapping yet). */
  bwUrl: string | null;
  theme: PanelTheme;
  /** Crossfade opacity — 1 while colorizing, animates to 0 once revealed. */
  opacity: number;
  showBadge: boolean;
}

/**
 * B&W placeholder + "Colorizing…" badge — design.md v4 §5.2/§7.2. Extracted
 * out of `PageView` (P8.3) so it matches Architecture.md §5's folder
 * structure; markup/styling unchanged from the original inline version.
 */
export function SkeletonPage({ bwUrl, theme, opacity, showBadge }: SkeletonPageProps) {
  return (
    <div
      className="absolute inset-0 transition-opacity duration-[450ms] ease-brut"
      style={{ opacity }}
    >
      {bwUrl ? (
        // eslint-disable-next-line @next/next/no-img-element -- backend-streamed bytes, not a static import next/image can optimize
        <img src={bwUrl} alt="" className="h-full w-full object-cover" />
      ) : (
        <PanelArt theme={theme} grayscale />
      )}
      <div
        className="absolute left-3.5 top-3.5 z-[4] flex items-center gap-2 border-2 border-[#0c0c0c] bg-marker px-2.5 py-1.5 font-mono text-[0.66rem] font-bold uppercase tracking-[0.1em] text-[#0c0c0c] transition-opacity duration-300"
        style={{ opacity: showBadge ? 1 : 0 }}
      >
        <span className="h-[7px] w-[7px] animate-live rounded-full bg-[#0c0c0c]" />
        Colorizing
      </div>
    </div>
  );
}
