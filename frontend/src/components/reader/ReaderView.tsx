'use client';

import { useQuery } from '@tanstack/react-query';
import { useEffect } from 'react';

import { LookaheadIndicator } from '@/components/reader/LookaheadIndicator';
import { PageView } from '@/components/reader/PageView';
import { ProgressBar } from '@/components/reader/ProgressBar';
import { ReaderChrome } from '@/components/reader/ReaderChrome';
import { themeIndexForId } from '@/components/shared/PanelArt';
import { Spinner } from '@/components/ui';
import { fetchMangaById } from '@/lib/api';
import { useReaderStore } from '@/store/useReaderStore';

export interface ReaderViewProps {
  mangaId: string;
  chapter: string;
}

/** Mock page count — every chapter reads as 18 pages until real chapter metadata exists. */
const TOTAL_PAGES = 18;
const START_PAGE = 3;

/**
 * `/read/[id]/[chapter]` — design.md v4 §8.6. Page position is mocked
 * client-side state (not a distinct URL per page), matching the reference
 * prototype's UX — the URL param is the chapter. Wired to the real
 * `useReaderStore` (built ahead of this exact caller back in Phase 7.5).
 */
export function ReaderView({ mangaId, chapter }: ReaderViewProps) {
  const { data: manga, isLoading } = useQuery({
    queryKey: ['manga', mangaId],
    queryFn: () => fetchMangaById(mangaId),
  });

  const storeChapter = useReaderStore((state) => state.chapter);
  const currentPage = useReaderStore((state) => state.currentPage);
  const colorizationMode = useReaderStore((state) => state.colorizationMode);
  const setChapter = useReaderStore((state) => state.setChapter);
  const setPage = useReaderStore((state) => state.setPage);
  const setColorizationMode = useReaderStore((state) => state.setColorizationMode);

  useEffect(() => {
    if (storeChapter !== chapter) {
      setChapter(mangaId, chapter);
      setPage(START_PAGE);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mangaId, chapter, storeChapter]);

  const page = currentPage || START_PAGE;

  if (isLoading || !manga) {
    return (
      <div className="flex justify-center py-24">
        <Spinner label="Loading chapter" />
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-[760px] pb-[60px]">
      <ReaderChrome
        mangaId={manga.id}
        mangaTitle={manga.title}
        chapter={chapter}
        totalChapters={manga.episodeCount ?? 24}
        mode={colorizationMode === 'manual' ? 'auto' : colorizationMode}
        onModeChange={setColorizationMode}
      />

      <PageView
        key={`${chapter}-${page}`}
        themeIndex={themeIndexForId(manga.id)}
        mode={colorizationMode}
      />

      <ProgressBar
        page={page}
        total={TOTAL_PAGES}
        onPrev={() => setPage(Math.max(1, page - 1))}
        onNext={() => setPage(Math.min(TOTAL_PAGES, page + 1))}
      />

      <LookaheadIndicator />
    </div>
  );
}
