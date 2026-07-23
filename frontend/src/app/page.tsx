import { Footer } from '@/components/layout/Footer';
import { Header } from '@/components/layout/Header';
import { FeaturedSeries } from '@/components/landing/FeaturedSeries';
import { Hero } from '@/components/landing/Hero';
import { HowItWorks } from '@/components/landing/HowItWorks';

/** Landing page (`/`) — public, unauthenticated. design.md §8.1. Phase 7.9. */
export default function HomePage() {
  return (
    <>
      <Header variant="marketing" />
      <main>
        <Hero />
        <HowItWorks />
        <FeaturedSeries />
      </main>
      <Footer />
    </>
  );
}
