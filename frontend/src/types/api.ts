/**
 * Domain types mirroring the backend's SQLAlchemy models field-for-field.
 *
 * There is no `/manga` or `/auth` router/schema on the backend yet (only
 * health/admin/websocket exist — see backend/src/routers/). These types are
 * the frontend's forward-declared contract for when those routers ship;
 * until then, `lib/mock-data.ts` is the only implementation that satisfies
 * them (see `lib/api.ts`).
 */

/**
 * Mirrors backend/src/schemas/catalog.py::MangaSummary (Phase 9 — real
 * MangaDex catalog data, not `anime_metadata` directly: Browse needs no
 * local row to exist). `status` is MangaDex's own vocabulary — there's no
 * "upcoming" concept on their side, unlike the old mock catalog's.
 */
export interface Manga {
  id: string;
  malId: number | null;
  title: string;
  synopsis: string | null;
  episodeCount: number | null;
  status: 'ongoing' | 'completed' | 'hiatus' | 'cancelled';
  coverUrl: string | null;
  dnaReady: boolean;
  /** Chapter label to link "Start reading" to. Only set on the detail-page
   * fetch (`fetchMangaById`) — `null`/absent on Browse list rows, mock
   * catalog entries, and when a title has no readable chapters at all. */
  firstChapter?: string | null;
}

/** "auto" mirrors backend/src/models/reading_status.py::colorization_mode. */
export type ColorizationMode = 'auto' | 'manual' | 'bw';

/** Mirrors backend/src/models/reading_status.py. */
export interface ReadingStatus {
  id: string;
  userId: string;
  mangaId: string;
  currentChapter: string | null;
  currentPage: number;
  colorizationMode: ColorizationMode;
}

/** Mirrors backend/src/schemas/auth.py::AuthUser (Phase 9 — a real `users` row). */
export interface AuthUser {
  id: string;
  email: string;
  name: string | null;
  avatarUrl: string | null;
}

export interface AuthSession {
  user: AuthUser;
  token: string;
}

/** Mirrors backend/src/schemas/reader.py::ChapterPage. */
export interface ChapterPage {
  index: number;
  status: 'colorizing' | 'colorized';
  /** `null` for mock-catalog manga / anime with no real MangaDex mapping yet. */
  bwUrl: string | null;
  /**
   * MangaDex @Home CDN URL for this page's B&W bytes (experiment Step C) — try
   * this first, fall back to `bwUrl` on any error. `null` when @Home resolution
   * failed or direct URLs are disabled; `bwUrl` alone is always sufficient.
   */
  bwDirectUrl: string | null;
  colorizedUrl: string | null;
}

/** Mirrors backend/src/schemas/reader.py::ChapterPagesResponse. */
export interface ChapterPagesResponse {
  chapterId: string;
  pages: ChapterPage[];
  prevChapter: string | null;
  nextChapter: string | null;
  nextChapterReady: boolean;
}

/** Mirrors backend/src/schemas/reader.py::ReadingProgress. */
export interface ReadingProgress {
  chapter: string | null;
  page: number | null;
  colorizationMode: ColorizationMode;
}

/** Mirrors backend/src/schemas/library.py::LibraryMangaSummary. */
export interface LibraryMangaSummary {
  id: string;
  title: string;
  coverUrl: string | null;
  episodeCount: number | null;
}

/**
 * Mirrors backend/src/schemas/library.py::LibraryEntry — a discriminated
 * union on `status` so `chapter`/`page`/`totalPages`'s nullability (only
 * ever null together, only for `'plan_to_read'`, P9.9/F-5.13) is a
 * compile-time guarantee, not a runtime null-check every caller re-derives.
 */
export interface LibraryProgressEntry {
  manga: LibraryMangaSummary;
  chapter: string;
  page: number;
  totalPages: number;
  colorizationMode: ColorizationMode;
  status: 'ready' | 'live' | 'bw';
}

export interface LibraryPlanToReadEntry {
  manga: LibraryMangaSummary;
  chapter: null;
  page: null;
  totalPages: null;
  colorizationMode: ColorizationMode;
  status: 'plan_to_read';
}

export type LibraryEntry = LibraryProgressEntry | LibraryPlanToReadEntry;
