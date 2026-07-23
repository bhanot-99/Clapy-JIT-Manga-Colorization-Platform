/**
 * Explicit, in-memory mocks — NOT calls to a real backend.
 *
 * The backend has no `/auth/*` or `/manga/*` routers yet (only health/admin/
 * websocket exist as of Phase 6). phases.md's own Phase 7 goal notes "P7 can
 * start as soon as P1 is done (frontend can mock data)" — this module is
 * that mock layer. `lib/api.ts` calls into it behind `NEXT_PUBLIC_USE_MOCK_API`
 * so swapping to the real endpoints later touches only that one file.
 */
import type { AuthSession, AuthUser, ChapterPagesResponse, Manga } from '@/types/api';

const MOCK_LATENCY_MS = 400;

function delay<T>(value: T): Promise<T> {
  return new Promise((resolve) => setTimeout(() => resolve(value), MOCK_LATENCY_MS));
}

export const MOCK_CATALOG: Manga[] = [
  {
    id: 'mock-neon-shadows',
    malId: null,
    title: 'Neon Shadows: Genesis',
    titleJapanese: null,
    synopsis:
      'In a sprawling metropolis where memories are currency, a rogue archivist uncovers a secret that threatens to unravel the fabric of reality itself.',
    episodeCount: 24,
    status: 'airing',
    coverUrl: null,
    dnaReady: true,
  },
  {
    id: 'mock-echoes-of-the-fallen',
    malId: null,
    title: 'Echoes of the Fallen',
    titleJapanese: null,
    synopsis: 'A lone knight wanders a cursed kingdom, hunting the source of an endless night.',
    episodeCount: 12,
    status: 'finished',
    coverUrl: null,
    dnaReady: true,
  },
  {
    id: 'mock-synapse-drifter',
    malId: null,
    title: 'Synapse Drifter',
    titleJapanese: null,
    synopsis: 'A mercenary hacker jacks into a dying mega-corp’s last defense grid.',
    episodeCount: 18,
    status: 'airing',
    coverUrl: null,
    dnaReady: false,
  },
  {
    id: 'mock-midnight-rain',
    malId: null,
    title: 'Midnight Rain',
    titleJapanese: null,
    synopsis: 'A slice-of-life drama following a bookshop owner through four rainy seasons.',
    episodeCount: 8,
    status: 'finished',
    coverUrl: null,
    dnaReady: true,
  },
  {
    id: 'mock-velocity-core',
    malId: null,
    title: 'Velocity Core',
    titleJapanese: null,
    synopsis: 'An underground street-racing league discovers their cars are being sentient-hacked.',
    episodeCount: 26,
    status: 'airing',
    coverUrl: null,
    dnaReady: false,
  },
  {
    id: 'mock-crystal-resonance',
    malId: null,
    title: 'Crystal Resonance',
    titleJapanese: null,
    synopsis: 'Ancient runes in a forgotten valley respond only to those who can still hear them.',
    episodeCount: 15,
    status: 'airing',
    coverUrl: null,
    dnaReady: true,
  },
  {
    id: 'mock-abyssal-knight',
    malId: null,
    title: 'Abyssal Knight',
    titleJapanese: null,
    synopsis: 'A cursed sword and its bearer wage a centuries-long war against an endless night.',
    episodeCount: 20,
    status: 'finished',
    coverUrl: null,
    dnaReady: true,
  },
  {
    id: 'mock-starlight-eyes',
    malId: null,
    title: 'Starlight Eyes',
    titleJapanese: null,
    synopsis: 'A stargazer discovers her telescope shows constellations that don’t exist yet.',
    episodeCount: 10,
    status: 'upcoming',
    coverUrl: null,
    dnaReady: false,
  },
  {
    id: 'mock-astraey',
    malId: null,
    title: 'Astraey',
    titleJapanese: null,
    synopsis: 'The last starship crew searching for a signal from a station lost decades ago.',
    episodeCount: 22,
    status: 'airing',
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
export interface MockLibraryEntry {
  manga: Manga;
  chapter: number;
  page: number;
  totalPages: number;
  status: 'ready' | 'live' | 'bw';
}

export const MOCK_LIBRARY: MockLibraryEntry[] = [
  { manga: MOCK_CATALOG[0], chapter: 5, page: 12, totalPages: 18, status: 'ready' },
  { manga: MOCK_CATALOG[2], chapter: 2, page: 4, totalPages: 20, status: 'live' },
  { manga: MOCK_CATALOG[4], chapter: 11, page: 20, totalPages: 22, status: 'ready' },
  { manga: MOCK_CATALOG[5], chapter: 1, page: 6, totalPages: 16, status: 'live' },
];

/** Mock sign-in / sign-up — accepts any non-empty email/password. */
export async function mockAuthenticate(email: string, _password: string): Promise<AuthSession> {
  const user: AuthUser = { id: `mock-user-${email}`, email };
  const token = `mock.${btoa(email)}.token`;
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

export async function mockFetchLibrary(): Promise<MockLibraryEntry[]> {
  return delay(MOCK_LIBRARY);
}

/** Every chapter reads as 18 pages until real chapter metadata exists (matches the old ReaderView constant). */
const MOCK_CHAPTER_PAGE_COUNT = 18;

/**
 * Mock chapter-open response — deliberately pre-`'colorized'` with no real
 * `bwUrl`/`colorizedUrl` (both `null`), so `PageView` falls back to
 * `PanelArt` fully revealed immediately, matching the reader's original
 * decorative demo look. There's no real WebSocket push to ever flip a
 * `'colorizing'` mock page to `'colorized'`, so starting it stuck would be
 * a regression, not a faithful "colorizing" simulation.
 */
export async function mockFetchChapterPages(
  mangaId: string,
  chapter: string,
): Promise<ChapterPagesResponse> {
  return delay({
    chapterId: `mock-chapter-${mangaId}-${chapter}`,
    pages: Array.from({ length: MOCK_CHAPTER_PAGE_COUNT }, (_, index) => ({
      index,
      status: 'colorized' as const,
      bwUrl: null,
      colorizedUrl: null,
    })),
  });
}
