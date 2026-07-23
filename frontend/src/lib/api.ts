/**
 * Typed fetch wrapper. `apiFetch` is what a real backend call goes through;
 * `authenticate`/`fetchFeaturedManga`/`fetchLibrary` currently delegate to
 * `mock-data.ts` because the backend has no `/auth`, `/manga`, or
 * `/reading-status` router yet (see api.ts's module docs in types/api.ts).
 * Flip `NEXT_PUBLIC_USE_MOCK_API=false` once those endpoints ship — no
 * caller needs to change.
 */
import { useAuthStore } from '@/store/useAuthStore';
import type { AuthSession, Manga } from '@/types/api';

import {
  mockAuthenticate,
  mockFetchFeaturedManga,
  mockFetchLibrary,
  mockFetchMangaById,
  mockFetchMangaCatalog,
  type MockLibraryEntry,
} from './mock-data';

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL ?? 'http://localhost:8000';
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

export async function fetchLibrary(): Promise<MockLibraryEntry[]> {
  if (USE_MOCK_API) return mockFetchLibrary();
  return apiFetch<MockLibraryEntry[]>('/reading-status');
}
