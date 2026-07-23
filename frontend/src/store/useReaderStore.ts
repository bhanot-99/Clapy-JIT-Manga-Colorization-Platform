import { create } from 'zustand';

import type { ColorizationMode } from '@/types/api';

interface ReaderState {
  mangaId: string | null;
  chapter: string | null;
  currentPage: number;
  colorizationMode: ColorizationMode;
  setChapter: (mangaId: string, chapter: string) => void;
  setPage: (page: number) => void;
  setColorizationMode: (mode: ColorizationMode) => void;
}

/**
 * Minimal shape only — the reader itself (PageView, WS-driven color swap,
 * pagination) is Phase 8 (design.md §8.7). This exists now purely so the
 * store shape is settled ahead of its real caller, matching this codebase's
 * established "built ahead of its caller" pattern (see memory.md).
 */
export const useReaderStore = create<ReaderState>((set) => ({
  mangaId: null,
  chapter: null,
  currentPage: 0,
  colorizationMode: 'auto',
  setChapter: (mangaId, chapter) => set({ mangaId, chapter, currentPage: 0 }),
  setPage: (page) => set({ currentPage: page }),
  setColorizationMode: (mode) => set({ colorizationMode: mode }),
}));
