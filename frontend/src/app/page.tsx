import { Footer } from '@/components/layout/Footer';
import { Header } from '@/components/layout/Header';
import { FeaturedSeries } from '@/components/landing/FeaturedSeries';
import { Hero } from '@/components/landing/Hero';
import { HowItWorks } from '@/components/landing/HowItWorks';
import { StatementBand } from '@/components/landing/StatementBand';

/** Landing page (`/`) — public, unauthenticated. design.md v4 §8.1. */
export default function HomePage() {
  return (
    <>
      <Header variant="marketing" />
      <main>
        <Hero />
        <FeaturedSeries />
        <StatementBand />
        <HowItWorks />
      </main>
      <Footer />
    </>
  );
}
