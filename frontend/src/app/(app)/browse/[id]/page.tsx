import { MangaDetailView } from '@/components/browse/MangaDetailView';

interface MangaDetailPageProps {
  params: Promise<{ id: string }>;
}

/** Async Server Component: awaits Next 16's Promise-typed params, then delegates to the client view. */
export default async function MangaDetailPage({ params }: MangaDetailPageProps) {
  const { id } = await params;
  return <MangaDetailView id={id} />;
}
