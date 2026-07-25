'use client';

import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect } from 'react';

import type { UseWebSocketResult } from '@/hooks/useWebSocket';
import { fetchChapterPages, toAbsoluteApiUrl } from '@/lib/api';
import type { ChapterPagesResponse } from '@/types/api';

export interface UseColorizedPageResult {
  status: 'colorizing' | 'colorized';
  bwUrl: string | null;
  /** MangaDex @Home direct URL for this page, tried before `bwUrl` (Step C). */
  bwDirectUrl: string | null;
  colorizedUrl: string | null;
  totalPages: number;
  /** Adjacent chapter labels + next-chapter readiness — P8.7/P8.10, chapter-level, not per-page. */
  prevChapter: string | null;
  nextChapter: string | null;
  nextChapterReady: boolean;
  isLoading: boolean;
  /** Set when the chapter genuinely can't be read (e.g. MangaDex has no
   * real hosted pages for it — external-link-only) — distinct from
   * `isLoading`, so callers can tell "still loading" from "confirmed
   * unreadable" instead of both collapsing to the same falsy state. */
  error: Error | null;
}

const FALLBACK_RESULT: Omit<UseColorizedPageResult, 'isLoading' | 'error'> = {
  status: 'colorizing',
  bwUrl: null,
  bwDirectUrl: null,
  colorizedUrl: null,
  totalPages: 0,
  prevChapter: null,
  nextChapter: null,
  nextChapterReady: false,
};

/**
 * Fetch + WS-subscribe for one page's colorization state (P8.5).
 *
 * Reads from a single shared TanStack Query cache entry per chapter (one
 * real `GET /manga/{id}/chapter/{chapter}` call, not one per page —
 * `fetchChapterPages` already resolves every page's state and dispatches
 * colorization for whatever's missing) and derives this one page's slice
 * by `pageIndex`. Live `page_colorized` pushes (via the shared `ws` from
 * `useWebSocket`, owned once by the caller — e.g. `ReaderView` — and
 * passed down) patch that same cache entry in place with `setQueryData`,
 * so there's one source of truth per chapter rather than parallel local
 * override state that could drift from a later refetch.
 */
export function useColorizedPage(
  mangaId: string,
  chapter: string,
  pageIndex: number,
  ws: UseWebSocketResult,
): UseColorizedPageResult {
  const queryClient = useQueryClient();
  const queryKey = ['chapter-pages', mangaId, chapter] as const;

  const { data, isLoading, error } = useQuery({
    queryKey,
    queryFn: () => fetchChapterPages(mangaId, chapter),
    enabled: Boolean(mangaId && chapter),
    // A 404 here ("chapter not found" / "no real MangaDex-hosted pages")
    // is a confirmed, non-transient result — retrying it just delays
    // showing the user the real reason, same "don't retry a definitive
    // 4xx" principle the backend's own OAuth code exchange fix applied.
    retry: false,
  });

  useEffect(() => {
    return ws.onPageColorized((event) => {
      if (event.manga_id !== mangaId || event.chapter !== chapter) return;
      const eventPageIndex = Number(event.page);
      queryClient.setQueryData<ChapterPagesResponse>(queryKey, (current) => {
        if (!current) return current;
        return {
          ...current,
          pages: current.pages.map((page) =>
            page.index === eventPageIndex
              ? {
                  ...page,
                  status: 'colorized' as const,
                  colorizedUrl: toAbsoluteApiUrl(event.image_url),
                }
              : page,
          ),
        };
      });
    });
    // queryKey's identity is derived fresh from mangaId/chapter every
    // render; depending on mangaId/chapter directly (already listed) covers
    // the same invalidation without an eslint false-positive on the array literal.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ws, mangaId, chapter, queryClient]);

  const chapterMeta = {
    totalPages: data?.pages.length ?? 0,
    prevChapter: data?.prevChapter ?? null,
    nextChapter: data?.nextChapter ?? null,
    nextChapterReady: data?.nextChapterReady ?? false,
  };

  const page = data?.pages.find((p) => p.index === pageIndex);
  if (!page) {
    return { ...FALLBACK_RESULT, ...chapterMeta, isLoading, error: error as Error | null };
  }
  return {
    status: page.status,
    bwUrl: page.bwUrl,
    bwDirectUrl: page.bwDirectUrl,
    colorizedUrl: page.colorizedUrl,
    ...chapterMeta,
    isLoading,
    error: error as Error | null,
  };
}
