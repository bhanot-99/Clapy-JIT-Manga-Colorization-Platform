'use client';

import { Search } from 'lucide-react';
import { useEffect, useState } from 'react';

export interface SearchBarProps {
  onSearch: (query: string) => void;
  placeholder?: string;
}

const DEBOUNCE_MS = 300;

/**
 * Debounced search input — design.md v4 §7.3. Plain debounce via
 * setTimeout/clearTimeout (no lodash — rules.md §3.2 prefers native APIs).
 * Pass a stable `onSearch` (e.g. a `useState` setter) so the debounce timer
 * doesn't reset on every parent re-render.
 */
export function SearchBar({
  onSearch,
  placeholder = 'Search series, author, genre…',
}: SearchBarProps) {
  const [value, setValue] = useState('');

  useEffect(() => {
    const timeout = setTimeout(() => onSearch(value.trim()), DEBOUNCE_MS);
    return () => clearTimeout(timeout);
  }, [value, onSearch]);

  return (
    <div className="flex max-w-[560px] border-brut border-ink bg-paper shadow-brut">
      <div className="flex items-center border-r-brut border-ink px-3.5 text-ink-mute">
        <Search aria-hidden size={18} strokeWidth={2.4} />
      </div>
      <input
        type="search"
        value={value}
        onChange={(event) => setValue(event.target.value)}
        placeholder={placeholder}
        aria-label="Search manga"
        className="h-[52px] w-full bg-transparent px-3 font-mono text-[0.9rem] text-ink placeholder:text-[0.8rem] placeholder:uppercase placeholder:tracking-[0.05em] placeholder:text-ink-mute focus:outline-none"
      />
    </div>
  );
}
