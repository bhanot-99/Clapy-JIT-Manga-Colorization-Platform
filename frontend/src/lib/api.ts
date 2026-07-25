/**
 * Typed fetch wrapper. `apiFetch` is what a real backend call goes through.
 * Every real backend router as of Phase 9 (`/auth/google/*`, `/manga`,
 * `/manga/detail/{id}`, `/reading-status`, per-manga reader/progress) has a
 * real implementation here. Every function still checks
 * `NEXT_PUBLIC_USE_MOCK_API` so flipping it stays a single-flag decision, no
 * caller needs to change.
 */
import { useAuthStore } from '@/store/useAuthStore';
import type {
  AuthSession,
  ChapterPagesResponse,
  ColorizationMode,
  LibraryEntry,
  Manga,
  ReadingProgress,
} from '@/types/api';

import {
  mockFetchChapterPages,
  mockFetchLibrary,
  mockFetchMangaById,
  mockFetchMangaCatalog,
  mockFetchReadingProgress,
  mockSaveReadingProgress,
  mockGoogleSignIn,
} from './mock-data';

export const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? 'http://localhost:8000';
const USE_MOCK_API = process.env.NEXT_PUBLIC_USE_MOCK_API !== 'false';

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

/** Bare fetch wrapper for real backend calls — attaches the bearer token, throws typed ApiError. */
export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const token = useAuthStore.getState().session?.token;
  try {
    const response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...init?.headers,
      },
    });
    if (!response.ok) {
      // Surface the backend's real error message (middleware/error_handler.py's
      // `{ "message": ... }` shape) instead of a generic "request failed" —
      // this is what let a confusing 400 read as a clear, actionable error.
      let message = `Request to ${path} failed`;
      try {
        const body = await response.json();
        if (typeof body?.message === 'string') message = body.message;
      } catch {
        // Non-JSON error body — keep the generic message.
      }
      // 401 means the JWT (60min expiry, no refresh flow — security.py) is
      // missing/expired. Previously this just surfaced as a raw "Token has
      // expired." string on whatever page made the call (e.g. the reader),
      // a dead end with no way back in. Clear the stale session and bounce
      // to sign-in instead, same as a real logout.
      if (response.status === 401) {
        useAuthStore.getState().clearSession();
        if (typeof window !== 'undefined' && !window.location.pathname.startsWith('/auth')) {
          window.location.href = '/auth?expired=1';
        }
      }
      throw new ApiError(message, response.status);
    }
    return (await response.json()) as T;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    throw new ApiError(`Network error calling ${path}: ${String(error)}`, 0);
  }
}

/**
 * "Sign in with Google" (F-5.12). Real mode navigates the whole page to the
 * backend's `/auth/google/login`, which redirects to Google's consent
 * screen — there's nothing to `await` here, the round-trip finishes on
 * `/auth/callback` (see `app/auth/callback/page.tsx`). Mock mode returns an
 * instant session, same UX the old email/password form had, so the rest of
 * the app stays clickable with zero Google setup.
 */
export function startGoogleSignIn(): Promise<AuthSession> | null {
  if (USE_MOCK_API) return mockGoogleSignIn();
  window.location.href = `${API_BASE_URL}/auth/google/login`;
  return null;
}

/** Raw shape `GET /manga` and `GET /manga/detail/{id}` actually return (snake_case Pydantic). */
interface RawMangaSummary {
  id: string;
  title: string;
  synopsis: string | null;
  status: Manga['status'];
  cover_url: string | null;
  mal_id: number | null;
  chapter_count: number | null;
  first_chapter?: string | null;
}

/** Real catalog rows never have DNA extracted yet (Phase 3 is offline-only,
 * never run against an arbitrary freshly-viewed MangaDex title) — `false`
 * here is accurate, not a placeholder. */
function fromRawMangaSummary(raw: RawMangaSummary): Manga {
  return {
    id: raw.id,
    malId: raw.mal_id,
    title: raw.title,
    synopsis: raw.synopsis,
    episodeCount: raw.chapter_count,
    status: raw.status,
    coverUrl: raw.cover_url,
    dnaReady: false,
    firstChapter: raw.first_chapter ?? null,
  };
}

export async function fetchMangaCatalog(query?: string): Promise<Manga[]> {
  if (USE_MOCK_API) return mockFetchMangaCatalog(query);
  const search = query ? `?q=${encodeURIComponent(query)}` : '';
  const raw = await apiFetch<RawMangaSummary[]>(`/manga${search}`);
  return raw.map(fromRawMangaSummary);
}

/**
 * Manga detail page (`/browse/[id]`) — `id` here is the MangaDex external
 * id Browse cards link on. Hits `GET /manga/detail/{external_id}`, which
 * get-or-creates the local `anime_metadata` row and (if signed in)
 * auto-adds it to Library (F-5.13) — real side effects, not just a read.
 * The response's `anime_id` (the internal id) is what's actually returned
 * as `Manga.id`, since that's what `/read/[id]/...` and Library key on.
 */
export async function fetchMangaById(id: string): Promise<Manga | null> {
  if (USE_MOCK_API) return mockFetchMangaById(id);
  try {
    const raw = await apiFetch<RawMangaSummary & { anime_id: string }>(`/manga/detail/${id}`);
    return fromRawMangaSummary({ ...raw, id: raw.anime_id });
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}

/**
 * Reader-page manga metadata (`/read/[id]/[chapter]`) — `id` here is
 * already the internal `anime_metadata.id` (the reader's own routing
 * convention, unchanged since Phase 8). A cheap local-only lookup, unlike
 * `fetchMangaById` — no MangaDex round-trip, no Library side effect.
 */
export async function fetchMangaMetadata(animeId: string): Promise<Manga | null> {
  if (USE_MOCK_API) return mockFetchMangaById(animeId);
  try {
    const raw = await apiFetch<RawMangaSummary>(`/manga/${animeId}`);
    return fromRawMangaSummary(raw);
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null;
    throw error;
  }
}

/** Raw shape `GET /reading-status` actually returns (snake_case Pydantic). */
interface RawLibraryEntry {
  manga: { id: string; title: string; cover_url: string | null; episode_count: number | null };
  chapter: string | null;
  page: number | null;
  total_pages: number | null;
  colorization_mode: ColorizationMode;
  status: 'ready' | 'live' | 'bw' | 'plan_to_read';
}

export async function fetchLibrary(): Promise<LibraryEntry[]> {
  if (USE_MOCK_API) return mockFetchLibrary();
  const raw = await apiFetch<RawLibraryEntry[]>('/reading-status');
  // The backend guarantees chapter/page/total_pages are non-null together
  // whenever status !== 'plan_to_read' (schemas/library.py) — a boundary
  // cast at the one place trusted server JSON becomes the discriminated
  // union type, not a runtime re-check of an already-validated invariant.
  return raw.map(
    (entry) =>
      ({
        manga: {
          id: entry.manga.id,
          title: entry.manga.title,
          coverUrl: entry.manga.cover_url,
          episodeCount: entry.manga.episode_count,
        },
        chapter: entry.chapter,
        page: entry.page,
        totalPages: entry.total_pages,
        colorizationMode: entry.colorization_mode,
        status: entry.status,
      }) as LibraryEntry,
  );
}

/** Raw shape `GET /manga/{id}/chapter/{chapter}` actually returns (snake_case Pydantic). */
interface RawChapterPagesResponse {
  chapter_id: string;
  pages: {
    index: number;
    status: 'colorizing' | 'colorized';
    bw_url: string;
    bw_direct_url: string | null;
    colorized_url: string | null;
  }[];
  prev_chapter: string | null;
  next_chapter: string | null;
  next_chapter_ready: boolean;
}

/** Prefixes a backend-relative path (e.g. `/manga/x/chapter/1/page/0/image?...`) with API_BASE_URL. */
export function toAbsoluteApiUrl(path: string): string {
  return `${API_BASE_URL}${path}`;
}

export async function fetchChapterPages(
  mangaId: string,
  chapter: string,
): Promise<ChapterPagesResponse> {
  if (USE_MOCK_API) return mockFetchChapterPages(mangaId, chapter);

  const raw = await apiFetch<RawChapterPagesResponse>(
    `/manga/${mangaId}/chapter/${encodeURIComponent(chapter)}`,
  );
  return {
    chapterId: raw.chapter_id,
    pages: raw.pages.map((page) => ({
      index: page.index,
      status: page.status,
      bwUrl: toAbsoluteApiUrl(page.bw_url),
      // Already absolute — it points at a MangaDex @Home node, not at us, so it
      // must not be prefixed with our own API base.
      bwDirectUrl: page.bw_direct_url ?? null,
      colorizedUrl: page.colorized_url ? toAbsoluteApiUrl(page.colorized_url) : null,
    })),
    prevChapter: raw.prev_chapter,
    nextChapter: raw.next_chapter,
    nextChapterReady: raw.next_chapter_ready,
  };
}

/** Raw shape `GET`/`PATCH /manga/{id}/progress` actually returns (snake_case Pydantic). */
interface RawReadingProgress {
  chapter: string | null;
  page: number | null;
  colorization_mode: ColorizationMode;
}

function fromRawProgress(raw: RawReadingProgress): ReadingProgress {
  return { chapter: raw.chapter, page: raw.page, colorizationMode: raw.colorization_mode };
}

export async function fetchReadingProgress(mangaId: string): Promise<ReadingProgress> {
  if (USE_MOCK_API) return mockFetchReadingProgress(mangaId);
  const raw = await apiFetch<RawReadingProgress>(`/manga/${mangaId}/progress`);
  return fromRawProgress(raw);
}

export async function saveReadingProgress(
  mangaId: string,
  chapter: string,
  page: number,
  colorizationMode?: ColorizationMode,
): Promise<ReadingProgress> {
  if (USE_MOCK_API) return mockSaveReadingProgress(mangaId, chapter, page, colorizationMode);
  const raw = await apiFetch<RawReadingProgress>(`/manga/${mangaId}/progress`, {
    method: 'PATCH',
    body: JSON.stringify({ chapter, page, colorization_mode: colorizationMode ?? null }),
  });
  return fromRawProgress(raw);
}
