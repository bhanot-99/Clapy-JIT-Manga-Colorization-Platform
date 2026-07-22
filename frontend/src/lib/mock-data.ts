/**
 * Explicit, in-memory mocks — NOT calls to a real backend.
 *
 * The backend has no `/auth/*` or `/manga/*` routers yet (only health/admin/
 * websocket exist as of Phase 6). phases.md's own Phase 7 goal notes "P7 can
 * start as soon as P1 is done (frontend can mock data)" — this module is
 * that mock layer. `lib/api.ts` calls into it behind `NEXT_PUBLIC_USE_MOCK_API`
 * so swapping to the real endpoints later touches only that one file.
 */
import type { AuthSession, AuthUser, Manga } from '@/types/api';

const MOCK_LATENCY_MS = 400;

function delay<T>(value: T): Promise<T> {
  return new Promise((resolve) => setTimeout(() => resolve(value), MOCK_LATENCY_MS));
}

export const MOCK_FEATURED_MANGA: Manga[] = [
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
