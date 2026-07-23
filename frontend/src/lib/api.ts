/**
 * Typed fetch wrapper. `apiFetch` is what a real backend call goes through.
 * `/auth`, `/manga`, and `/reading-status` are all real backend routers as
 * of Phase 8 — `fetchFeaturedManga`/`fetchMangaCatalog`/`fetchMangaById`
 * still delegate to `mock-data.ts` because there's no real manga *catalog*
 * endpoint yet (only the per-manga reader/progress/library routes Phase 8
 * built). Every function here still checks `NEXT_PUBLIC_USE_MOCK_API` so
 * flipping it stays a single-flag decision, no caller needs to change.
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
  mockAuthenticate,
  mockFetchChapterPages,
  mockFetchFeaturedManga,
  mockFetchLibrary,
  mockFetchMangaById,
  mockFetchMangaCatalog,
  mockFetchReadingProgress,
  mockSaveReadingProgress,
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
      throw new ApiError(`Request to ${path} failed`, response.status);
    }
    return (await response.json()) as T;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    throw new ApiError(`Network error calling ${path}: ${String(error)}`, 0);
  }
}

export async function authenticate(email: string, password: string): Promise<AuthSession> {
  if (USE_MOCK_API) return mockAuthenticate(email, password);
  return apiFetch<AuthSession>('/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  });
}

/** `/auth/login` and `/auth/signup` are functionally identical on the backend
 * (see routers/auth.py) — this only exists so `AuthForm`'s "Sign up" tab
 * hits the endpoint its own label promises, rather than silently reusing
 * `authenticate()`/`/auth/login` for both tabs. */
export async function signup(email: string, password: string): Promise<AuthSession> {
  if (USE_MOCK_API) return mockAuthenticate(email, password);
  return apiFetch<AuthSession>('/auth/signup', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  });
}

export async function fetchFeaturedManga(): Promise<Manga[]> {
  if (USE_MOCK_API) return mockFetchFeaturedManga();
  return apiFetch<Manga[]>('/manga/featured');
}

export async function fetchMangaCatalog(query?: string): Promise<Manga[]> {
  if (USE_MOCK_API) return mockFetchMangaCatalog(query);
  const search = query ? `?q=${encodeURIComponent(query)}` : '';
  return apiFetch<Manga[]>(`/manga${search}`);
}

export async function fetchMangaById(id: string): Promise<Manga | null> {
  if (USE_MOCK_API) return mockFetchMangaById(id);
  return apiFetch<Manga>(`/manga/${id}`);
}

/** Raw shape `GET /reading-status` actually returns (snake_case Pydantic). */
interface RawLibraryEntry {
  manga: { id: string; title: string; cover_url: string | null; episode_count: number | null };
  chapter: string;
  page: number;
  total_pages: number;
  colorization_mode: ColorizationMode;
  status: 'ready' | 'live' | 'bw';
}

export async function fetchLibrary(): Promise<LibraryEntry[]> {
  if (USE_MOCK_API) return mockFetchLibrary();
  const raw = await apiFetch<RawLibraryEntry[]>('/reading-status');
  return raw.map((entry) => ({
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
  }));
}

/** Raw shape `GET /manga/{id}/chapter/{chapter}` actually returns (snake_case Pydantic). */
interface RawChapterPagesResponse {
  chapter_id: string;
  pages: {
    index: number;
    status: 'colorizing' | 'colorized';
    bw_url: string;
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
