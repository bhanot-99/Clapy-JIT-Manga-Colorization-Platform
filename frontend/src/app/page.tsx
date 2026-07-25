import { Footer } from '@/components/layout/Footer';
import { Header } from '@/components/layout/Header';
import { Hero } from '@/components/landing/Hero';
import { HowItWorks } from '@/components/landing/HowItWorks';
import { StatementBand } from '@/components/landing/StatementBand';

/**
 * Landing page (`/`) — public, unauthenticated. design.md v4 §8.1.
 *
 * Deviates from that spec in one way: §8.1's "Featured (cards,
 * hover-to-color)" beat between Hero and StatementBand was removed on
 * request. `components/landing/Featured.tsx` went with it, since the landing
 * page was its only caller.
 */
export default function HomePage() {
  return (
    <>
      <Header variant="marketing" />
      <main>
        <Hero />
        <StatementBand />
        <HowItWorks />
      </main>
      <Footer />
    </>
  );
}
