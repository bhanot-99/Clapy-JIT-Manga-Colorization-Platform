import { ScrollReveal } from '@/components/shared/ScrollReveal';

/** Full-bleed ink-filled statement band — design.md v4 §8.1. */
export function StatementBand() {
  return (
    <div className="border-y-brut border-ink bg-ink py-[clamp(46px,7vw,84px)] text-bone">
      <ScrollReveal className="mx-auto max-w-[1100px] px-4 sm:px-6 lg:px-10">
        <div className="mb-5 inline-flex items-center gap-2 font-mono text-[0.72rem] font-bold uppercase tracking-[0.18em] text-bone">
          <span className="h-2 w-2 animate-live rounded-full bg-marker" />
          The point
        </div>
        <h2 className="font-display text-display-md font-black uppercase leading-[0.92]">
          Black &amp; white is a{' '}
          <em className="not-italic text-transparent [-webkit-text-stroke:2.5px_var(--bone)]">
            waiting room
          </em>
          . <span className="text-volt">We ship the exit.</span>
        </h2>
      </ScrollReveal>
    </div>
  );
}
