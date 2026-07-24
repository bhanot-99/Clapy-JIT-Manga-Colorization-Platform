import { Footer } from '@/components/layout/Footer';
import { Header } from '@/components/layout/Header';
import { Featured } from '@/components/landing/Featured';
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
        <Featured />
        <StatementBand />
        <HowItWorks />
      </main>
      <Footer />
    </>
  );
}
