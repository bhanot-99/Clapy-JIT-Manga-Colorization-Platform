'use client';

import { useState } from 'react';

import { PanelArt, type PanelTheme } from '@/components/shared/PanelArt';

export interface SkeletonPageProps {
  /** Real B&W page URL once resolved, or `null` to fall back to `PanelArt`
   * (mock-data rows / anime with no real MangaDex mapping yet). */
  bwUrl: string | null;
  /** MangaDex @Home CDN URL to try *before* `bwUrl` (experiment Step C).
   * `null` disables the direct path and uses `bwUrl` alone. */
  bwDirectUrl?: string | null;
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
export function SkeletonPage({
  bwUrl,
  bwDirectUrl = null,
  theme,
  opacity,
  showBadge,
}: SkeletonPageProps) {
  // Step C's failover, kept deliberately dumb: prefer the CDN node MangaDex
  // gave us, and on the first error fall back to our own proxy for good. @Home
  // assignments are short-lived and individual edges do go bad, so a direct URL
  // can never be the only source — but a failure costs one retry, not a
  // reload-until-it-works loop.
  //
  // The failure is stored *as the URL that failed* rather than as a boolean, so
  // a new page (or a re-resolved @Home URL) gets a fresh attempt for free —
  // otherwise one bad edge early in a chapter would permanently demote every
  // later page to the proxy. Same tagged-state pattern `useAuthenticatedImage`
  // uses, and for the same reason: it derives the reset instead of writing it
  // from an effect (`react-hooks/set-state-in-effect`).
  const [failedUrl, setFailedUrl] = useState<string | null>(null);
  const directFailed = bwDirectUrl !== null && failedUrl === bwDirectUrl;
  const source = !directFailed && bwDirectUrl ? bwDirectUrl : bwUrl;

  return (
    <div
      className="absolute inset-0 transition-opacity duration-[450ms] ease-brut"
      style={{ opacity }}
    >
      {source ? (
        // eslint-disable-next-line @next/next/no-img-element -- backend-streamed bytes, not a static import next/image can optimize
        <img
          src={source}
          alt=""
          className="h-full w-full object-contain"
          onError={() => setFailedUrl(source)}
        />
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
