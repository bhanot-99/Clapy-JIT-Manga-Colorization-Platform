import nextCoreWebVitals from 'eslint-config-next/core-web-vitals';
import nextTypescript from 'eslint-config-next/typescript';

// Next.js 16's eslint-config-next now ships native flat-config arrays
// (module.exports = [...]) rather than legacy `.eslintrc`-style shareable
// configs — spread them directly instead of bridging through FlatCompat's
// `.extends()`, which is only for the old string-registered-plugin shape
// and corrupts on these (its legacy JSON-schema validator chokes on the
// modern plugin objects' own circular self-references).
const eslintConfig = [
  ...nextCoreWebVitals,
  ...nextTypescript,
  {
    rules: {
      '@typescript-eslint/no-unused-vars': ['error', { argsIgnorePattern: '^_' }],
      'react/no-unescaped-entities': 'off',
    },
  },
  {
    // next.config.js is CommonJS by convention (Next.js loads it directly
    // via require, no build step) — @next/mdx's own setup docs (P10.8) use
    // `require('@next/mdx')` here, which is the standard pattern, not an
    // app-code violation.
    files: ['next.config.js'],
    rules: {
      '@typescript-eslint/no-require-imports': 'off',
    },
  },
  {
    ignores: ['.next/**', 'node_modules/**', 'tests/e2e/**', 'playwright-report/**'],
  },
];

export default eslintConfig;
