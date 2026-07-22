'use client';

import { Eye, Search, Wand2 } from 'lucide-react';
import { useEffect, useRef } from 'react';

import { Card } from '@/components/ui';
import { EASE_DECEL, prefersReducedMotion, registerGsap } from '@/lib/motion';

const STEPS = [
  {
    icon: Search,
    title: 'Choose',
    description: 'Pick any manga from the catalog — no upload, no setup.',
  },
  {
    icon: Wand2,
    title: 'AI Colorize',
    description:
      "Visual DNA extracted from the anime adaptation guides SDXL to color every panel in the show's true palette.",
  },
  {
    icon: Eye,
    title: 'Enjoy',
    description: 'Color arrives while you read — the next chapter is already waiting.',
  },
];

/** "How it works" 3-step section — scroll-triggered stagger reveal (design.md §5.5). */
export function HowItWorks() {
  const sectionRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (prefersReducedMotion() || !sectionRef.current) return;

    const gsap = registerGsap();
    const cards = sectionRef.current.querySelectorAll('[data-step-card]');

    const tween = gsap.from(cards, {
      opacity: 0,
      y: 40,
      stagger: 0.15,
      duration: 0.6,
      ease: EASE_DECEL,
      scrollTrigger: {
        trigger: sectionRef.current,
        start: 'top 80%',
        toggleActions: 'play none none reverse',
      },
    });

    return () => {
      tween.scrollTrigger?.kill();
      tween.kill();
    };
  }, []);

  return (
    <section id="how-it-works" className="mx-auto max-w-[1280px] px-4 py-24 sm:px-6 lg:px-8">
      <h2 className="text-center font-display text-display-lg font-semibold">
        The magic behind the scenes.
      </h2>
      <div ref={sectionRef} className="mt-12 grid gap-6 sm:grid-cols-3">
        {STEPS.map(({ icon: Icon, title, description }) => (
          <Card key={title} data-step-card>
            <div className="mb-4 flex h-10 w-10 items-center justify-center rounded-full bg-accent-soft text-accent">
              <Icon size={20} aria-hidden />
            </div>
            <h3 className="font-display text-display-sm font-semibold">{title}</h3>
            <p className="mt-2 text-body-sm text-ink-700">{description}</p>
          </Card>
        ))}
      </div>
    </section>
  );
}
