import { QueryClient } from '@tanstack/react-query';

/** Shared TanStack Query defaults. One instance per browser tab (see AppProviders). */
export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 60_000,
        retry: 2,
        refetchOnWindowFocus: false,
      },
    },
  });
}
