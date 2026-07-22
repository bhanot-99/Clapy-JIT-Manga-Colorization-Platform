import type { Config } from 'tailwindcss';

/**
 * Tailwind config — colors + tokens mirror /design.md.
 * Keep in sync: any change here must also update design.md §2 / §3.
 */
const config: Config = {
  content: ['./src/**/*.{ts,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        ink: {
          900: 'rgb(var(--color-ink-900) / <alpha-value>)',
          700: 'rgb(var(--color-ink-700) / <alpha-value>)',
          500: 'rgb(var(--color-ink-500) / <alpha-value>)',
          300: 'rgb(var(--color-ink-300) / <alpha-value>)',
        },
        paper: {
          DEFAULT: 'rgb(var(--color-paper) / <alpha-value>)',
          elevated: 'rgb(var(--color-paper-elevated) / <alpha-value>)',
        },
        accent: {
          DEFAULT: 'rgb(var(--color-accent) / <alpha-value>)',
          hover: 'rgb(var(--color-accent-hover) / <alpha-value>)',
          soft: 'rgb(var(--color-accent-soft) / <alpha-value>)',
        },
        marker: 'rgb(var(--color-marker) / <alpha-value>)',
        success: 'rgb(var(--color-success) / <alpha-value>)',
        warning: 'rgb(var(--color-warning) / <alpha-value>)',
        danger: 'rgb(var(--color-danger) / <alpha-value>)',
      },
      fontFamily: {
        // CSS variables set by next/font/google in app/layout.tsx — see design.md §3.1.
        display: ['var(--font-sora)', 'system-ui', 'sans-serif'],
        body: ['var(--font-inter)', 'system-ui', 'sans-serif'],
        mono: ['var(--font-jetbrains-mono)', 'ui-monospace', 'monospace'],
      },
      fontSize: {
        'display-2xl': ['4.5rem', { lineHeight: '1.05', letterSpacing: '-0.02em' }],
        'display-xl': ['3.5rem', { lineHeight: '1.1', letterSpacing: '-0.02em' }],
        'display-lg': ['2.5rem', { lineHeight: '1.15', letterSpacing: '-0.015em' }],
        'display-md': ['2rem', { lineHeight: '1.2', letterSpacing: '-0.01em' }],
        'display-sm': ['1.5rem', { lineHeight: '1.3' }],
        'body-lg': ['1.125rem', { lineHeight: '1.6' }],
        body: ['1rem', { lineHeight: '1.6' }],
        'body-sm': ['0.875rem', { lineHeight: '1.55' }],
        caption: ['0.75rem', { lineHeight: '1.5' }],
      },
      transitionTimingFunction: {
        'ease-decel': 'cubic-bezier(0.16, 1, 0.3, 1)',
        'ease-accel': 'cubic-bezier(0.7, 0, 0.84, 0)',
      },
      transitionDuration: {
        'motion-fast': '150ms',
        'motion-base': '250ms',
        'motion-slow': '400ms',
      },
      boxShadow: {
        // Tinted to --color-ink-900 (flips with theme) rather than flat black — see design.md §4.4.
        paper: '0 1px 3px rgb(var(--color-ink-900) / 0.06)',
        lift: '0 12px 24px -8px rgb(var(--color-ink-900) / 0.12)',
        modal: '0 24px 48px -12px rgb(var(--color-ink-900) / 0.18)',
      },
    },
  },
  plugins: [],
};

export default config;
