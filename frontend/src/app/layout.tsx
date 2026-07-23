import type { Metadata } from 'next';
import type { ReactNode } from 'react';

import { AppProviders } from '@/components/providers/AppProviders';

import '../styles/globals.css';

// No custom fonts — plain system font stack (Tailwind's default font-sans/font-mono)
// until a design pass picks a typeface. See design.md.

export const metadata: Metadata = {
  title: 'Neural Palette — Color arrives in a blink.',
  description: 'Stateless AI middleware that colorizes black-and-white manga in real time.',
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body className="min-h-screen bg-white text-gray-900 dark:bg-gray-950 dark:text-gray-50">
        <AppProviders>{children}</AppProviders>
      </body>
    </html>
  );
}
