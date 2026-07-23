import { ReaderView } from '@/components/reader/ReaderView';

interface ReaderPageProps {
  params: Promise<{ id: string; chapter: string }>;
}

/**
 * `/read/[id]/[chapter]` — design.md v4 §8.6. Async Server Component
 * awaiting Next 16's Promise-typed `params`, same pattern as
 * `browse/[id]/page.tsx`, delegating to the client `<ReaderView>`.
 */
export default async function ReaderPage({ params }: ReaderPageProps) {
  const { id, chapter } = await params;
  return <ReaderView mangaId={id} chapter={chapter} />;
}
