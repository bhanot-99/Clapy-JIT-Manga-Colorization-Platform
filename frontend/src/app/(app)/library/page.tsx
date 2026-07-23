'use client';

import { useQueryClient, useQuery } from '@tanstack/react-query';

import { LibraryCard } from '@/components/library/LibraryCard';
import { ScrollReveal } from '@/components/shared/ScrollReveal';
import { Spinner } from '@/components/ui';
import { fetchLibrary, saveReadingProgress } from '@/lib/api';
import type { ColorizationMode, LibraryEntry } from '@/types/api';

const LIBRARY_QUERY_KEY = ['library'] as const;

/**
 * Library (`/library`) — design.md v4 §8.4. Real `GET /reading-status`
 * (P8.11), auto-populated from the caller's `reading_status` rows — the
 * same mock-gated `fetchLibrary()` pattern as Browse just now resolves to
 * a real backend call. The reading-mode toggle on each card writes through
 * to `reading_status.colorization_mode` via `saveReadingProgress` (P8.8),
 * optimistically patching the query cache so the toggle doesn't wait on a
 * round-trip to visibly flip.
 */
export default function LibraryPage() {
  const queryClient = useQueryClient();
  const { data: entries, isLoading } = useQuery({
    queryKey: LIBRARY_QUERY_KEY,
    queryFn: fetchLibrary,
  });

  function handleModeChange(mangaId: string, mode: ColorizationMode) {
    queryClient.setQueryData<LibraryEntry[]>(LIBRARY_QUERY_KEY, (current) =>
      current?.map((entry) =>
        entry.manga.id === mangaId ? { ...entry, colorizationMode: mode } : entry,
      ),
    );
    const target = entries?.find((entry) => entry.manga.id === mangaId);
    // Toggle only ever renders for a progress entry (LibraryCard's own
    // "plan to read" branch has no mode toggle to click in the first place).
    if (target && target.status !== 'plan_to_read') {
      // `void` only silences the lint warning, not an actual rejection —
      // same fire-and-forget-must-actually-catch fix as useReadingProgress.
      saveReadingProgress(mangaId, target.chapter, target.page, mode).catch((error: unknown) => {
        console.warn('saveReadingProgress failed (non-fatal):', error);
      });
    }
  }

  return (
    <div>
      <div className="mb-3.5 font-mono text-[0.72rem] font-bold uppercase tracking-[0.18em]">
        § Library · /library
      </div>
      <h1 className="mb-2 font-display text-display-lg font-black uppercase">
        Continue <span className="text-volt">reading.</span>
      </h1>
      <p className="mb-8 max-w-[56ch] text-ink-soft">
        Auto-populated from where you left off. Everything here was re-queued for color the moment
        you signed in — nothing to bookmark by hand.
      </p>

      {isLoading ? (
        <div className="flex justify-center py-16">
          <Spinner label="Loading library" />
        </div>
      ) : (
        <ScrollReveal
          stagger
          className="grid grid-cols-[repeat(auto-fill,minmax(320px,1fr))] gap-5"
        >
          {entries?.map((entry) => (
            <LibraryCard
              key={`${entry.manga.id}-${entry.chapter}`}
              entry={entry}
              onModeChange={handleModeChange}
            />
          ))}
        </ScrollReveal>
      )}
    </div>
  );
}
