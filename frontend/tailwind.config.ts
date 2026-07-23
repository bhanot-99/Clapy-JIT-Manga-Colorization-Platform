import type { Config } from 'tailwindcss';

/**
 * Neo-brutalist token layer — design.md v4 §2.4/§2.5/§3.5/§4.4. Every color
 * is a CSS custom property (globals.css) so light/dark just flips the
 * property values; Tailwind only maps names onto them.
 */
const config: Config = {
  content: ['./src/**/*.{ts,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        bone: 'var(--bone)',
        paper: 'var(--paper)',
        ink: {
          DEFAULT: 'var(--ink)',
          soft: 'var(--ink-soft)',
          mute: 'var(--ink-mute)',
        },
        volt: { DEFAULT: 'var(--volt)', ink: 'var(--volt-ink)' },
        cyan: 'var(--cyan)',
        magenta: 'var(--magenta)',
        yellow: 'var(--yellow)',
        marker: 'var(--marker)',
      },
      fontFamily: {
        display: ['var(--font-display)', 'system-ui', 'sans-serif'],
        mono: ['var(--font-mono)', 'ui-monospace', 'monospace'],
        body: ['var(--font-body)', 'system-ui', 'sans-serif'],
      },
      fontSize: {
        'display-hero': [
          'clamp(3.1rem,9vw,6.6rem)',
          { lineHeight: '0.9', letterSpacing: '-0.035em' },
        ],
        'display-lg': ['clamp(1.9rem,5vw,3.2rem)', { lineHeight: '0.95', letterSpacing: '-0.03em' }],
        'display-md': ['clamp(2rem,6vw,4.4rem)', { lineHeight: '0.92', letterSpacing: '-0.03em' }],
        'card-title': ['1.15rem', { lineHeight: '1.05', letterSpacing: '-0.01em' }],
        'body-lg': ['clamp(1rem,1.5vw,1.18rem)', { lineHeight: '1.55' }],
        label: ['0.74rem', { lineHeight: '1.4', letterSpacing: '0.08em' }],
        caption: ['0.7rem', { lineHeight: '1.5', letterSpacing: '0.04em' }],
      },
      spacing: {
        section: 'clamp(46px, 7vw, 86px)',
        block: 'clamp(26px, 4vw, 44px)',
      },
      borderWidth: { brut: '2.5px' },
      boxShadow: {
        // Hard offset, zero blur, tinted to --ink so it flips with theme.
        'brut-sm': '4px 4px 0 var(--ink)',
        brut: '6px 6px 0 var(--ink)',
        'brut-lg': '10px 10px 0 var(--ink)',
        'brut-sm-hover': '6px 6px 0 var(--ink)',
        'brut-hover': '9px 9px 0 var(--ink)',
        'brut-lg-hover': '13px 13px 0 var(--ink)',
        'brut-active': '1px 1px 0 var(--ink)',
      },
      borderRadius: { none: '0px' },
      transitionTimingFunction: {
        brut: 'cubic-bezier(0.16,1,0.3,1)',
        'brut-accel': 'cubic-bezier(0.7,0,0.84,0)',
      },
      transitionDuration: {
        fast: '150ms',
        base: '250ms',
        slow: '450ms',
      },
      keyframes: {
        live: {
          '0%, 100%': { opacity: '1' },
          '50%': { opacity: '.35' },
        },
        ticker: {
          to: { transform: 'translateX(-50%)' },
        },
      },
      animation: {
        live: 'live 1.4s infinite',
        ticker: 'ticker 26s linear infinite',
      },
    },
  },
  plugins: [],
};

export default config;
