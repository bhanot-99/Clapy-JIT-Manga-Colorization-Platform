/**
 * Domain types mirroring the backend's SQLAlchemy models field-for-field.
 *
 * There is no `/manga` or `/auth` router/schema on the backend yet (only
 * health/admin/websocket exist — see backend/src/routers/). These types are
 * the frontend's forward-declared contract for when those routers ship;
 * until then, `lib/mock-data.ts` is the only implementation that satisfies
 * them (see `lib/api.ts`).
 */

/** Mirrors backend/src/models/anime_metadata.py. */
export interface Manga {
  id: string;
  malId: number | null;
  title: string;
  titleJapanese: string | null;
  synopsis: string | null;
  episodeCount: number | null;
  status: 'airing' | 'finished' | 'upcoming';
  coverUrl: string | null;
  dnaReady: boolean;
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

/**
 * No `users` table exists on the backend — `reading_status.user_id` is just
 * an opaque JWT `sub` string. This shape is the frontend's minimal working
 * definition of "the signed-in principal" until a real user model exists.
 */
export interface AuthUser {
  id: string;
  email: string;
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

/** Mirrors backend/src/schemas/library.py::LibraryEntry. */
export interface LibraryEntry {
  manga: LibraryMangaSummary;
  chapter: string;
  page: number;
  totalPages: number;
  colorizationMode: ColorizationMode;
  status: 'ready' | 'live' | 'bw';
}
