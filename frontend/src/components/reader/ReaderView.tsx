'use client';

import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useEffect } from 'react';

import { LookaheadIndicator } from '@/components/reader/LookaheadIndicator';
import { PageView } from '@/components/reader/PageView';
import { ProgressBar } from '@/components/reader/ProgressBar';
import { ReaderChrome } from '@/components/reader/ReaderChrome';
import { themeIndexForId } from '@/components/shared/PanelArt';
import { Button, Spinner } from '@/components/ui';
import { useColorizedPage } from '@/hooks/useColorizedPage';
import { useKeyboardShortcuts } from '@/hooks/useKeyboardShortcuts';
import { useOnlineStatus } from '@/hooks/useOnlineStatus';
import { useReadingProgress } from '@/hooks/useReadingProgress';
import { useSwipeNavigation } from '@/hooks/useSwipeNavigation';
import { useWebSocket } from '@/hooks/useWebSocket';
import { trackEvent } from '@/lib/analytics';
import { ApiError, fetchMangaMetadata } from '@/lib/api';
import { useAuthStore } from '@/store/useAuthStore';
import { useReaderStore } from '@/store/useReaderStore';
import type { ColorizationMode } from '@/types/api';

export interface ReaderViewProps {
  mangaId: string;
  chapter: string;
}

const START_PAGE = 1;
/** Until a page's real total is known (first fetch in flight), assume this many. */
const FALLBACK_TOTAL_PAGES = 18;

/**
 * Sizing for the fit-to-one-screen reader on md+ screens. Without this the
 * column is a plain stack topped by a 3:4 page frame at the full 760px column
 * width — a 1013px-tall page — so the route always overflowed (measured: 601px
 * of scroll at 1440x900, 421px at 1920x1080, 781px on a 1440x720 laptop).
 *
 * `--reader-chrome-above` is everything between the top of the viewport and
 * `<main>`'s padding box, measured in a real browser rather than derived from
 * class names: `Header` renders 68px (its `h-[66px]` plus a 2px
 * `border-b-brut`) and the ticker strip below it is 37px. Reading it off the
 * DOM matters — the obvious guess of 66px from `Header`'s own class left
 * exactly 39px of residual scroll at every viewport size.
 *
 * `--reader-pad` mirrors `AppLayout`'s `<main>` vertical padding, which the
 * column then cancels with negative margins. That padding is right for
 * Browse/Library but on this route it is 108px taken straight out of the page
 * image for no reading benefit.
 *
 * Kept as CSS variables rather than Tailwind arbitrary values because
 * `clamp()` nested inside `calc()` is the shape Tailwind v3's arbitrary-value
 * parser mangles.
 *
 * Not applied below md: on a phone a height-fitted page would be uselessly
 * small, and filling the width while scrolling is the right reading posture
 * there — so mobile keeps the original width-driven `aspect-[3/4]`.
 */
const READER_FIT = {
  '--reader-chrome-above': '105px',
  '--reader-pad': 'clamp(30px, 5vw, 54px)',
} as React.CSSProperties;

/**
 * `/read/[id]/[chapter]` — design.md v4 §8.6. Page position is client-side
 * state (not a distinct URL per page), matching the reference prototype's
 * UX — the URL param is the chapter. Wired to the real `useReaderStore`
 * (P7.5), P8.4/P8.5's `useWebSocket`/`useColorizedPage`, and P8.9's
 * `useReadingProgress` (restore-on-load + save-on-change) — `mangaId` here
 * is `anime_metadata.id` (what `/read/[id]/[chapter]` actually navigates
 * on), matching the reader router's own `anime_id` path param, not
 * MangaDex's own manga UUID.
 */
export function ReaderView({ mangaId, chapter }: ReaderViewProps) {
  const router = useRouter();
  const { data: manga, isLoading } = useQuery({
    queryKey: ['manga', mangaId],
    queryFn: () => fetchMangaMetadata(mangaId),
  });

  const storeChapter = useReaderStore((state) => state.chapter);
  const currentPage = useReaderStore((state) => state.currentPage);
  const colorizationMode = useReaderStore((state) => state.colorizationMode);
  const setChapter = useReaderStore((state) => state.setChapter);
  const setPage = useReaderStore((state) => state.setPage);
  const setColorizationMode = useReaderStore((state) => state.setColorizationMode);

  const progress = useReadingProgress(mangaId);
  const defaultColorizationMode = useAuthStore((state) => state.defaultColorizationMode);

  // Initializes state for a freshly-opened chapter exactly once: waits for
  // the restore fetch so a saved position (P8.9) can be applied before the
  // first paint of this chapter, rather than flashing page 1 then jumping.
  // A manga with no saved progress at all falls back to the reader's
  // account-default mode (P8.13) instead of always "auto".
  useEffect(() => {
    if (storeChapter === chapter || progress.isLoading) return;
    setChapter(mangaId, chapter);
    trackEvent('chapter_opened', { mangaId, chapter });

    // reading_status is one row per (user, manga) — `chapter`/`page` only
    // restore when it's *this exact* chapter; `colorizationMode` is a
    // manga-wide preference, so it applies whenever any row exists at all,
    // even one saved from a different chapter. No row at all (never opened
    // this manga before) falls back to the account-default mode (P8.13).
    const savedProgress = progress.progress;
    const matchesThisChapter = savedProgress?.chapter === chapter && savedProgress.page != null;
    setPage(matchesThisChapter ? savedProgress!.page! + 1 : START_PAGE);
    setColorizationMode(
      savedProgress?.chapter != null ? savedProgress.colorizationMode : defaultColorizationMode,
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mangaId, chapter, storeChapter, progress.isLoading]);

  const page = currentPage || START_PAGE;

  const ws = useWebSocket();
  const colorizedPage = useColorizedPage(mangaId, chapter, page - 1, ws);
  // `totalPages` is only "not known yet" while genuinely loading — once
  // loaded, 0 is a real, confirmed answer (a chapter with no real
  // MangaDex-hosted pages), not a signal to fall back to a fake page
  // count. Real bug found live: `colorizedPage.totalPages || FALLBACK`
  // treated a confirmed 0 the same as "still loading," which silently
  // rendered an endless loop of fake placeholder pages for an unreadable
  // chapter instead of surfacing the real error below.
  const totalPages = colorizedPage.isLoading ? FALLBACK_TOTAL_PAGES : colorizedPage.totalPages;

  function goPrev() {
    if (page > 1) {
      const target = page - 1;
      setPage(target);
      progress.save(chapter, target - 1, colorizationMode);
      return;
    }
    if (colorizedPage.prevChapter) {
      progress.save(colorizedPage.prevChapter, 0, colorizationMode);
      router.push(`/read/${mangaId}/${colorizedPage.prevChapter}`);
    }
  }

  function goNext() {
    if (page < totalPages) {
      const target = page + 1;
      setPage(target);
      progress.save(chapter, target - 1, colorizationMode);
      return;
    }
    if (colorizedPage.nextChapter) {
      progress.save(colorizedPage.nextChapter, 0, colorizationMode);
      router.push(`/read/${mangaId}/${colorizedPage.nextChapter}`);
    }
  }

  function handleModeChange(mode: ColorizationMode) {
    setColorizationMode(mode);
    progress.save(chapter, page - 1, mode);
  }

  const swipeHandlers = useSwipeNavigation({ onSwipeLeft: goNext, onSwipeRight: goPrev });
  useKeyboardShortcuts({ onNext: goNext, onPrev: goPrev });
  const isOnline = useOnlineStatus();

  if (isLoading || !manga) {
    return (
      <div className="flex justify-center py-24">
        <Spinner label="Loading chapter" />
      </div>
    );
  }

  // Confirmed unreadable (real bug found live: this used to render an
  // infinite loop of fake placeholder pages instead) — most commonly a
  // licensed title with no real MangaDex-hosted pages, only external
  // (non-MangaDex) readers.
  if (colorizedPage.error) {
    const message =
      colorizedPage.error instanceof ApiError
        ? colorizedPage.error.message
        : "This chapter isn't readable right now.";
    return (
      <div className="flex flex-col items-center gap-4 py-24 text-center">
        <p className="max-w-[52ch] text-ink-soft">{message}</p>
        <Link href="/browse">
          <Button size="sm">← Back to Browse</Button>
        </Link>
      </div>
    );
  }

  return (
    <div
      className={
        'mx-auto flex max-w-[760px] flex-col pb-[60px] ' +
        'md:my-[calc(var(--reader-pad)*-1)] md:h-[calc(100dvh-var(--reader-chrome-above))] md:pb-0'
      }
      style={READER_FIT}
    >
      <ReaderChrome
        mangaId={manga.id}
        mangaTitle={manga.title}
        chapter={chapter}
        totalChapters={manga.episodeCount ?? 24}
        mode={colorizationMode === 'manual' ? 'auto' : colorizationMode}
        onModeChange={handleModeChange}
      />

      {/* P8.17 — offline fallback: TanStack Query's default `networkMode:
          "online"` already pauses refetches and keeps whatever's cached
          (bwUrl/colorizedUrl included, served from the browser's own HTTP
          cache once loaded once) rather than clearing it — this banner is
          just the honest "why nothing's updating" signal on top of that
          behavior, not a separate caching mechanism. */}
      {!isOnline && (
        <div className="mt-4 border-brut border-dashed border-ink bg-paper px-4 py-3 font-mono text-[0.72rem] uppercase tracking-[0.05em] text-ink-soft">
          Offline — showing the last cached pages. Reconnect to keep colorizing.
        </div>
      )}

      {/* touch-pan-y: lets vertical page scroll through untouched while this
          handles horizontal swipes itself (P8.15).
          min-h-0 + flex-1: this is the one element that absorbs whatever
          height the fixed chrome above and below doesn't use. `min-h-0` is
          load-bearing — without it a flex item refuses to shrink below its
          content's intrinsic height and the page would push the column
          past the viewport again, which is the original bug. */}
      <div className="touch-pan-y md:mt-[26px] md:min-h-0 md:flex-1" {...swipeHandlers}>
        <PageView
          key={`${chapter}-${page}`}
          themeIndex={themeIndexForId(manga.id)}
          mode={colorizationMode}
          status={colorizedPage.status}
          bwUrl={colorizedPage.bwUrl}
          bwDirectUrl={colorizedPage.bwDirectUrl}
          colorizedUrl={colorizedPage.colorizedUrl}
        />
      </div>

      <ProgressBar
        page={page}
        total={totalPages}
        onPrev={goPrev}
        onNext={goNext}
        prevDisabled={page <= 1 && !colorizedPage.prevChapter}
        nextDisabled={page >= totalPages && !colorizedPage.nextChapter}
        prevCrossesChapter={page <= 1 && Boolean(colorizedPage.prevChapter)}
        nextCrossesChapter={page >= totalPages && Boolean(colorizedPage.nextChapter)}
      />

      <LookaheadIndicator
        hasNextChapter={Boolean(colorizedPage.nextChapter)}
        ready={colorizedPage.nextChapterReady}
      />
    </div>
  );
}
