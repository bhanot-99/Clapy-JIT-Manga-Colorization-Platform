'use client';

import { useReducedMotion } from 'framer-motion';
import { useEffect, useRef, useState } from 'react';

import { SkeletonPage } from '@/components/reader/SkeletonPage';
import { PanelArt, themeForIndex } from '@/components/shared/PanelArt';
import { useAuthenticatedImage } from '@/hooks/useAuthenticatedImage';
import type { ColorizationMode } from '@/types/api';

export interface PageViewProps {
  themeIndex: number;
  /** `'bw'` ("Simple" mode) holds the grayscale layer permanently, no crossfade. */
  mode: ColorizationMode;
  /** Real fetch/colorize state from `useColorizedPage` (P8.5). */
  status: 'colorizing' | 'colorized';
  bwUrl: string | null;
  /** MangaDex @Home direct URL, tried before `bwUrl` (experiment Step C). */
  bwDirectUrl?: string | null;
  colorizedUrl: string | null;
}

/**
 * One B&W → colorized page — design.md v4 §5.2/§7.2 `<PageView>`. Driven by
 * `useColorizedPage`'s real `status`/`bwUrl`/`colorizedUrl` (P8.5) rather
 * than a decorative timer — the crossfade fires only on a genuine
 * colorizing → colorized *transition* while mounted (a live WebSocket
 * push), never on initial mount, so an already-cached page renders
 * revealed immediately with no pointless B&W flash. Reduced motion swaps
 * instantly; `mode === 'bw'` skips the reveal entirely (the reader stays
 * B&W by choice, regardless of `status`).
 *
 * `PanelArt` remains the graceful fallback whenever `bwUrl`/`colorizedUrl`
 * is `null` — mock-catalog manga and anime with no real MangaDex mapping
 * yet (`anime_metadata.external_id` unset) never real-fetch a page, same
 * fallback precedent as `MangaCard`'s cover-art handling (P7.17).
 *
 * The caller keys this component by page/chapter (`<PageView key={pageKey}
 * .../>`) so a genuine remount — not a manual state reset inside an effect
 * — is what restarts state for a brand new page.
 */
export function PageView({
  themeIndex,
  mode,
  status,
  bwUrl,
  bwDirectUrl = null,
  colorizedUrl,
}: PageViewProps) {
  const reducedMotion = useReducedMotion();
  const theme = themeForIndex(themeIndex);
  const revealed = mode !== 'bw' && status === 'colorized';

  // bwUrl/colorizedUrl point at reader.py's get_page_image. When they arrive
  // signed (the default), the hook passes them through untouched and the tags
  // below load them natively; when they arrive unsigned it falls back to
  // fetching with a Bearer header and handing over a blob: URL, since a plain
  // <img src> cannot attach that header. bwDirectUrl points at a MangaDex
  // @Home node instead of at us and is never header-authed.
  const authedBwUrl = useAuthenticatedImage(bwUrl);
  const authedBwDirectUrl = useAuthenticatedImage(bwDirectUrl);
  const authedColorizedUrl = useAuthenticatedImage(colorizedUrl);

  const [grayOpacity, setGrayOpacity] = useState(revealed ? 0 : 1);
  const wasRevealed = useRef(revealed);

  useEffect(() => {
    if (wasRevealed.current === revealed) return;
    wasRevealed.current = revealed;
    setGrayOpacity(revealed ? 0 : 1);
  }, [revealed]);

  const renderedGrayOpacity = reducedMotion ? (revealed ? 0 : 1) : grayOpacity;

  return (
    <div className="relative mt-[26px] aspect-[3/4] overflow-hidden border-brut border-ink bg-[#0c0c0c] shadow-brut-lg">
      <div className="absolute inset-0">
        {authedColorizedUrl ? (
          // eslint-disable-next-line @next/next/no-img-element -- backend-streamed bytes, not a static import next/image can optimize
          <img src={authedColorizedUrl} alt="" className="h-full w-full object-cover" />
        ) : (
          <PanelArt theme={theme} />
        )}
      </div>
      <SkeletonPage
        bwUrl={authedBwUrl}
        bwDirectUrl={authedBwDirectUrl}
        theme={theme}
        opacity={renderedGrayOpacity}
        showBadge={!revealed}
      />
    </div>
  );
}
