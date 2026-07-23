/**
 * Explicit, in-memory mocks — NOT calls to a real backend.
 *
 * The backend has no `/auth/*` or `/manga/*` routers yet (only health/admin/
 * websocket exist as of Phase 6). phases.md's own Phase 7 goal notes "P7 can
 * start as soon as P1 is done (frontend can mock data)" — this module is
 * that mock layer. `lib/api.ts` calls into it behind `NEXT_PUBLIC_USE_MOCK_API`
 * so swapping to the real endpoints later touches only that one file.
 */
import type {
  AuthSession,
  AuthUser,
  ChapterPagesResponse,
  ColorizationMode,
  LibraryEntry,
  Manga,
  ReadingProgress,
} from '@/types/api';

const MOCK_LATENCY_MS = 400;

function delay<T>(value: T): Promise<T> {
  return new Promise((resolve) => setTimeout(() => resolve(value), MOCK_LATENCY_MS));
}

export const MOCK_CATALOG: Manga[] = [
  {
    id: 'mock-neon-shadows',
    malId: null,
    title: 'Neon Shadows: Genesis',
    synopsis:
      'In a sprawling metropolis where memories are currency, a rogue archivist uncovers a secret that threatens to unravel the fabric of reality itself.',
    episodeCount: 24,
    status: 'ongoing',
    coverUrl: null,
    dnaReady: true,
  },
  {
    id: 'mock-echoes-of-the-fallen',
    malId: null,
    title: 'Echoes of the Fallen',
    synopsis: 'A lone knight wanders a cursed kingdom, hunting the source of an endless night.',
    episodeCount: 12,
    status: 'completed',
    coverUrl: null,
    dnaReady: true,
  },
  {
    id: 'mock-synapse-drifter',
    malId: null,
    title: 'Synapse Drifter',
    synopsis: 'A mercenary hacker jacks into a dying mega-corp’s last defense grid.',
    episodeCount: 18,
    status: 'ongoing',
    coverUrl: null,
    dnaReady: false,
  },
  {
    id: 'mock-midnight-rain',
    malId: null,
    title: 'Midnight Rain',
    synopsis: 'A slice-of-life drama following a bookshop owner through four rainy seasons.',
    episodeCount: 8,
    status: 'completed',
    coverUrl: null,
    dnaReady: true,
  },
  {
    id: 'mock-velocity-core',
    malId: null,
    title: 'Velocity Core',
    synopsis: 'An underground street-racing league discovers their cars are being sentient-hacked.',
    episodeCount: 26,
    status: 'ongoing',
    coverUrl: null,
    dnaReady: false,
  },
  {
    id: 'mock-crystal-resonance',
    malId: null,
    title: 'Crystal Resonance',
    synopsis: 'Ancient runes in a forgotten valley respond only to those who can still hear them.',
    episodeCount: 15,
    status: 'ongoing',
    coverUrl: null,
    dnaReady: true,
  },
  {
    id: 'mock-abyssal-knight',
    malId: null,
    title: 'Abyssal Knight',
    synopsis: 'A cursed sword and its bearer wage a centuries-long war against an endless night.',
    episodeCount: 20,
    status: 'completed',
    coverUrl: null,
    dnaReady: true,
  },
  {
    id: 'mock-starlight-eyes',
    malId: null,
    title: 'Starlight Eyes',
    synopsis: 'A stargazer discovers her telescope shows constellations that don’t exist yet.',
    episodeCount: 10,
    status: 'hiatus',
    coverUrl: null,
    dnaReady: false,
  },
  {
    id: 'mock-astraey',
    malId: null,
    title: 'Astraey',
    synopsis: 'The last starship crew searching for a signal from a station lost decades ago.',
    episodeCount: 22,
    status: 'ongoing',
    coverUrl: null,
    dnaReady: true,
  },
];

export const MOCK_FEATURED_MANGA: Manga[] = MOCK_CATALOG.slice(0, 5);

/**
 * Mock "continue reading" entries — design.md v4 §8.4. `status` mirrors
 * what the real `reading_status` + lookahead engine would report per this
 * chapter: `ready` (colorized, F-1.3), `live` (the background lookahead
 * job — F-1.4 — is colorizing this chapter right now), `bw` (not yet
 * queued). Not a fabricated field: it's what the real Phase 8 wiring
 * reports per-chapter, just hand-authored here instead of read from Redis.
 */
export const MOCK_LIBRARY: LibraryEntry[] = [
  {
    manga: MOCK_CATALOG[0],
    chapter: '5',
    page: 12,
    totalPages: 18,
    colorizationMode: 'auto',
    status: 'ready',
  },
  {
    manga: MOCK_CATALOG[2],
    chapter: '2',
    page: 4,
    totalPages: 20,
    colorizationMode: 'auto',
    status: 'live',
  },
  {
    manga: MOCK_CATALOG[4],
    chapter: '11',
    page: 20,
    totalPages: 22,
    colorizationMode: 'auto',
    status: 'ready',
  },
  {
    manga: MOCK_CATALOG[5],
    chapter: '1',
    page: 6,
    totalPages: 16,
    colorizationMode: 'auto',
    status: 'live',
  },
  {
    // "Plan to read" (P9.9/F-5.13) — viewed via Browse, never opened a
    // chapter yet, so there's no chapter/page/progress bar to show.
    manga: MOCK_CATALOG[6],
    chapter: null,
    page: null,
    totalPages: null,
    colorizationMode: 'auto',
    status: 'plan_to_read',
  },
];

/** In-memory reading-progress store, seeded from `MOCK_LIBRARY` — mock-mode
 * equivalent of a `reading_status` row, mutated as the mock reader is used
 * so revisiting a chapter/page within the same session actually restores. */
const mockProgressStore = new Map<
  string,
  { chapter: string; page: number; colorizationMode: ColorizationMode }
>(
  MOCK_LIBRARY.filter((entry) => entry.status !== 'plan_to_read').map((entry) => [
    entry.manga.id,
    { chapter: entry.chapter, page: entry.page, colorizationMode: entry.colorizationMode },
  ]),
);

/** Mock "Sign in with Google" — an instant fake session, no real OAuth round-trip. */
export async function mockGoogleSignIn(): Promise<AuthSession> {
  const user: AuthUser = {
    id: 'mock-user-google',
    email: 'reader@example.com',
    name: 'Mock Reader',
    avatarUrl: null,
  };
  const token = 'mock.google-sign-in.token';
  return delay({ user, token });
}

export async function mockFetchFeaturedManga(): Promise<Manga[]> {
  return delay(MOCK_FEATURED_MANGA);
}

export async function mockFetchMangaCatalog(query?: string): Promise<Manga[]> {
  if (!query) return delay(MOCK_CATALOG);
  const needle = query.toLowerCase();
  return delay(MOCK_CATALOG.filter((manga) => manga.title.toLowerCase().includes(needle)));
}

export async function mockFetchMangaById(id: string): Promise<Manga | null> {
  return delay(MOCK_CATALOG.find((manga) => manga.id === id) ?? null);
}

export async function mockFetchLibrary(): Promise<LibraryEntry[]> {
  return delay(MOCK_LIBRARY);
}

/** Every chapter reads as 18 pages until real chapter metadata exists (matches the old ReaderView constant). */
const MOCK_CHAPTER_PAGE_COUNT = 18;
/** Mock chapters span 1-24, matching every mock manga's `episodeCount`. */
const MOCK_CHAPTER_COUNT = 24;

/**
 * Mock chapter-open response — deliberately pre-`'colorized'` with no real
 * `bwUrl`/`colorizedUrl` (both `null`), so `PageView` falls back to
 * `PanelArt` fully revealed immediately, matching the reader's original
 * decorative demo look. There's no real WebSocket push to ever flip a
 * `'colorizing'` mock page to `'colorized'`, so starting it stuck would be
 * a regression, not a faithful "colorizing" simulation.
 *
 * `prevChapter`/`nextChapter`/`nextChapterReady` are derived from the
 * chapter number the same way the real chapter feed's ordering would be —
 * every mock chapter is always "ready", matching this mock layer's
 * everything-already-colorized demo posture.
 */
export async function mockFetchChapterPages(
  mangaId: string,
  chapter: string,
): Promise<ChapterPagesResponse> {
  const chapterNum = Number(chapter);
  const prevChapter = chapterNum > 1 ? String(chapterNum - 1) : null;
  const nextChapter = chapterNum < MOCK_CHAPTER_COUNT ? String(chapterNum + 1) : null;

  return delay({
    chapterId: `mock-chapter-${mangaId}-${chapter}`,
    pages: Array.from({ length: MOCK_CHAPTER_PAGE_COUNT }, (_, index) => ({
      index,
      status: 'colorized' as const,
      bwUrl: null,
      colorizedUrl: null,
    })),
    prevChapter,
    nextChapter,
    nextChapterReady: nextChapter !== null,
  });
}

export async function mockFetchReadingProgress(mangaId: string): Promise<ReadingProgress> {
  const saved = mockProgressStore.get(mangaId);
  return delay(
    saved
      ? { chapter: saved.chapter, page: saved.page, colorizationMode: saved.colorizationMode }
      : { chapter: null, page: null, colorizationMode: 'auto' as const },
  );
}

export async function mockSaveReadingProgress(
  mangaId: string,
  chapter: string,
  page: number,
  colorizationMode?: ColorizationMode,
): Promise<ReadingProgress> {
  const existing = mockProgressStore.get(mangaId);
  const next = {
    chapter,
    page,
    colorizationMode: colorizationMode ?? existing?.colorizationMode ?? 'auto',
  };
  mockProgressStore.set(mangaId, next);
  return delay(next);
}
