'use client';

import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useCallback } from 'react';

import { fetchReadingProgress, saveReadingProgress } from '@/lib/api';
import type { ColorizationMode, ReadingProgress } from '@/types/api';

export interface UseReadingProgressResult {
  progress: ReadingProgress | undefined;
  isLoading: boolean;
  /** Persists the reader's exact position, and optionally a mode change (P8.8). */
  save: (chapter: string, page: number, colorizationMode?: ColorizationMode) => void;
}

/**
 * Save + restore the caller's reading position for one manga (P8.9),
 * backed by `GET`/`PATCH /manga/{id}/progress` (real) or the in-memory
 * mock store (`lib/mock-data.ts`). `page` is a 0-based index throughout —
 * mirrors `reading_status.current_page` exactly, matching every other
 * page-index convention already established by `useColorizedPage`.
 *
 * `save` fires-and-forgets (no loading/error state exposed) — a missed
 * progress write just means a slightly stale restore point next time, not
 * a broken read, so it's deliberately not blocking any UI on its result.
 */
export function useReadingProgress(mangaId: string): UseReadingProgressResult {
  const queryClient = useQueryClient();
  const queryKey = ['reading-progress', mangaId] as const;

  const { data: progress, isLoading } = useQuery({
    queryKey,
    queryFn: () => fetchReadingProgress(mangaId),
    enabled: Boolean(mangaId),
  });

  const save = useCallback(
    (chapter: string, page: number, colorizationMode?: ColorizationMode) => {
      queryClient.setQueryData<ReadingProgress>(queryKey, (current) => ({
        chapter,
        page,
        colorizationMode: colorizationMode ?? current?.colorizationMode ?? 'auto',
      }));
      // `void` only silences the "unhandled promise" *lint* warning — it
      // does not catch an actual rejection. Real bug found live: a fetch
      // aborted by an in-flight chapter navigation (or any other transient
      // failure) surfaced as an uncaught rejection / Next.js dev "Runtime
      // Error" overlay, even though this save is explicitly meant to be
      // best-effort (see this hook's own module docstring).
      saveReadingProgress(mangaId, chapter, page, colorizationMode).catch((error: unknown) => {
        console.warn('saveReadingProgress failed (non-fatal):', error);
      });
      void queryClient.invalidateQueries({ queryKey: ['library'] });
    },
    // queryKey's identity is derived fresh from mangaId every render;
    // depending on mangaId directly (already listed) covers the same
    // invalidation without an eslint false-positive on the array literal.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [mangaId, queryClient],
  );

  return { progress, isLoading, save };
}
