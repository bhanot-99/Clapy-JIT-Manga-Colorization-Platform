'use client';

import { useQuery } from '@tanstack/react-query';

import { LibraryCard } from '@/components/library/LibraryCard';
import { ScrollReveal } from '@/components/shared/ScrollReveal';
import { Spinner } from '@/components/ui';
import { fetchLibrary } from '@/lib/api';

/**
 * Library (`/library`) — design.md v4 §8.4. Populated from mock
 * reading-status entries (`lib/mock-data.ts::MOCK_LIBRARY`) via the same
 * mock-gated `fetchLibrary()` pattern as Browse; Phase 8 swaps in real
 * `reading_status` rows without any caller here changing.
 */
export default function LibraryPage() {
  const { data: entries, isLoading } = useQuery({
    queryKey: ['library'],
    queryFn: fetchLibrary,
  });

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
            <LibraryCard key={`${entry.manga.id}-${entry.chapter}`} entry={entry} />
          ))}
        </ScrollReveal>
      )}
    </div>
  );
}
