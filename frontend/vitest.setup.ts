import { cleanup } from '@testing-library/react';
import { afterEach } from 'vitest';

import '@testing-library/jest-dom/vitest';

// RTL's automatic cleanup only self-registers when `afterEach` is a global
// (i.e. vitest.config.ts's `test.globals: true`) — this config deliberately
// keeps globals off (explicit imports everywhere else in this codebase), so
// cleanup must be wired by hand or DOM from one test leaks into the next.
afterEach(() => {
  cleanup();
});
