'use client';

import { useReducedMotion } from 'framer-motion';
import { useEffect, useState } from 'react';

import { PanelArt, themeForIndex } from '@/components/shared/PanelArt';
import type { ColorizationMode } from '@/types/api';

export interface PageViewProps {
  themeIndex: number;
  /** `'bw'` ("Simple" mode) holds the grayscale layer permanently, no crossfade. */
  mode: ColorizationMode;
}

/**
 * One B&W → colorized page — design.md v4 §5.2/§7.2 `<PageView>`. The
 * grayscale layer cross-fades to 0 over ~450ms while the "Colorizing" badge
 * fades out over ~200ms — perceived duration ~350ms, matching the
 * page→color stat on the landing hero. Reduced motion swaps instantly;
 * `mode === 'bw'` skips the reveal entirely (the reader stays B&W by choice).
 *
 * `simple`/`reducedMotion` are rendered as derived overrides rather than
 * synced into `grayOpacity`/`badgeOpacity` state. The caller keys this
 * component by page/chapter (`<PageView key={pageKey} .../>`) so a genuine
 * remount — not a manual state reset inside an effect — is what restarts
 * the crossfade on every page change; the effect below only ever schedules
 * the fade-out timers, never resets state synchronously.
 */
export function PageView({ themeIndex, mode }: PageViewProps) {
  const reducedMotion = useReducedMotion();
  const [grayOpacity, setGrayOpacity] = useState(1);
  const [badgeOpacity, setBadgeOpacity] = useState(1);
  const theme = themeForIndex(themeIndex);
  const simple = mode === 'bw';

  useEffect(() => {
    if (simple || reducedMotion) return;
    const grayTimer = setTimeout(() => setGrayOpacity(0), 350);
    const badgeTimer = setTimeout(() => setBadgeOpacity(0), 700);
    return () => {
      clearTimeout(grayTimer);
      clearTimeout(badgeTimer);
    };
  }, [simple, reducedMotion]);

  const renderedGrayOpacity = simple ? 1 : reducedMotion ? 0 : grayOpacity;
  const renderedBadgeOpacity = simple ? 0 : reducedMotion ? 0 : badgeOpacity;

  return (
    <div className="relative mt-[26px] aspect-[3/4] overflow-hidden border-brut border-ink bg-[#0c0c0c] shadow-brut-lg">
      <div
        className="absolute left-3.5 top-3.5 z-[4] flex items-center gap-2 border-2 border-[#0c0c0c] bg-marker px-2.5 py-1.5 font-mono text-[0.66rem] font-bold uppercase tracking-[0.1em] text-[#0c0c0c] transition-opacity duration-300"
        style={{ opacity: renderedBadgeOpacity }}
      >
        <span className="h-[7px] w-[7px] animate-live rounded-full bg-[#0c0c0c]" />
        Colorizing
      </div>
      <div className="absolute inset-0">
        <PanelArt theme={theme} />
      </div>
      <div
        className="absolute inset-0 transition-opacity duration-[450ms] ease-brut"
        style={{ opacity: renderedGrayOpacity }}
      >
        <PanelArt theme={theme} grayscale />
      </div>
    </div>
  );
}
