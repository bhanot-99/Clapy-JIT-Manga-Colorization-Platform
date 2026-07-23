import { BookOpen, Eye, Sparkles } from 'lucide-react';

import { ScrollReveal } from '@/components/shared/ScrollReveal';

const STEPS = [
  {
    no: '01',
    icon: BookOpen,
    title: 'Open a page',
    description:
      'Start reading any series. Every page you land on is queued the instant it enters view.',
  },
  {
    no: '02',
    icon: Sparkles,
    title: 'We colorize',
    description:
      'The model paints the panel in about 350ms, guided by Visual DNA extracted from the anime adaptation. A live seam shows the ink filling in.',
  },
  {
    no: '03',
    icon: Eye,
    title: 'You read',
    description:
      'Color cross-fades in before you finish the first panel. Prefer B&W? One toggle, always.',
  },
];

/** "How it works" 3-step section — design.md v4 §8.1. Outlined numbers fill volt on hover. */
export function HowItWorks() {
  return (
    <div id="how-it-works" className="mx-auto max-w-[1320px] px-4 py-section sm:px-6 lg:px-10">
      <div className="mb-block">
        <div className="mb-3.5 font-mono text-[0.72rem] font-bold uppercase tracking-[0.18em]">
          § How it works
        </div>
        <h2 className="font-display text-display-lg font-black uppercase">
          Three steps.
          <br />
          <span className="text-volt">Zero waiting.</span>
        </h2>
      </div>

      <ScrollReveal
        stagger
        className="grid grid-cols-1 border-brut border-ink bg-paper shadow-brut-lg max-[900px]:grid-cols-1 min-[901px]:grid-cols-3"
      >
        {STEPS.map(({ no, icon: Icon, title, description }, i) => (
          <div
            key={title}
            className={[
              'group relative p-[clamp(22px,3vw,34px)] transition-colors duration-[250ms] ease-brut hover:bg-bone',
              i < STEPS.length - 1
                ? 'border-ink max-[900px]:border-b-brut min-[901px]:border-r-brut'
                : '',
            ].join(' ')}
          >
            <Icon
              size={26}
              strokeWidth={2}
              className="absolute right-[clamp(22px,3vw,34px)] top-[clamp(22px,3vw,34px)] text-ink-mute"
              aria-hidden
            />
            <div className="font-display text-[clamp(2.4rem,5vw,3.6rem)] font-black leading-[0.8] text-transparent transition-[color,-webkit-text-stroke-color] duration-[250ms] [-webkit-text-stroke:2px_var(--ink)] group-hover:text-volt group-hover:[-webkit-text-stroke-color:var(--volt)]">
              {no}
            </div>
            <h3 className="mt-4 font-display text-[1.15rem] font-extrabold uppercase tracking-[-0.01em]">
              {title}
            </h3>
            <p className="mt-2 text-[0.95rem] text-ink-soft">{description}</p>
          </div>
        ))}
      </ScrollReveal>
    </div>
  );
}
