import type { Config } from 'tailwindcss';

/**
 * Plain Tailwind defaults — no custom design system. The prior custom
 * color/typography/shadow/motion tokens were removed at the user's request
 * ("remove the designing, keep the components"); this file is intentionally
 * bare so a future design pass starts from Tailwind's stock palette/scale.
 */
const config: Config = {
  content: ['./src/**/*.{ts,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {},
  },
  plugins: [],
};

export default config;
