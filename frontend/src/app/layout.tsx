import { Inter, JetBrains_Mono, Sora, Zen_Kaku_Gothic_New } from 'next/font/google';
import type { Metadata } from 'next';
import type { ReactNode } from 'react';

import { AppProviders } from '@/components/providers/AppProviders';

import '../styles/globals.css';

// design.md §3.1 font stack, self-hosted via next/font (no manual <link> waterfall —
// see ESLint's @next/next/no-page-custom-font, which that pattern trips in App Router).
const sora = Sora({
  subsets: ['latin'],
  weight: ['400', '500', '600', '700'],
  variable: '--font-sora',
  display: 'swap',
});
const inter = Inter({
  subsets: ['latin'],
  weight: ['400', '500', '600'],
  variable: '--font-inter',
  display: 'swap',
});
const jetbrainsMono = JetBrains_Mono({
  subsets: ['latin'],
  weight: ['400', '500'],
  variable: '--font-jetbrains-mono',
  display: 'swap',
});
const zenKakuGothicNew = Zen_Kaku_Gothic_New({
  subsets: ['latin'],
  weight: ['500', '700'],
  variable: '--font-zen-kaku-gothic-new',
  display: 'swap',
});

export const metadata: Metadata = {
  title: 'Neural Palette — Color arrives in a blink.',
  description: 'Stateless AI middleware that colorizes black-and-white manga in real time.',
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html
      lang="en"
      suppressHydrationWarning
      className={`${sora.variable} ${inter.variable} ${jetbrainsMono.variable} ${zenKakuGothicNew.variable}`}
    >
      <body className="min-h-screen bg-paper text-ink-900">
        <AppProviders>{children}</AppProviders>
      </body>
    </html>
  );
}
