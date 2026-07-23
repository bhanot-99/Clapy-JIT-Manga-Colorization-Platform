import { Eye, Search, Wand2 } from 'lucide-react';

import { Card } from '@/components/ui';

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

/** "How it works" 3-step section — plain static content, no motion library. */
export function HowItWorks() {
  return (
    <section id="how-it-works" className="mx-auto max-w-6xl px-4 py-24 sm:px-6 lg:px-8">
      <h2 className="text-center text-4xl font-semibold">The magic behind the scenes.</h2>
      <div className="mt-12 grid gap-6 sm:grid-cols-3">
        {STEPS.map(({ icon: Icon, title, description }) => (
          <Card key={title}>
            <div className="mb-4 flex h-10 w-10 items-center justify-center rounded-full bg-blue-50 text-blue-600 dark:bg-blue-950 dark:text-blue-400">
              <Icon size={20} aria-hidden />
            </div>
            <h3 className="text-xl font-semibold">{title}</h3>
            <p className="mt-2 text-sm text-gray-600 dark:text-gray-400">{description}</p>
          </Card>
        ))}
      </div>
    </section>
  );
}
