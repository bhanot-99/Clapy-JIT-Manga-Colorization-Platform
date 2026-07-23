'use client';

import { Search } from 'lucide-react';
import { useEffect, useState } from 'react';

export interface SearchBarProps {
  onSearch: (query: string) => void;
  placeholder?: string;
}

const DEBOUNCE_MS = 300;

/**
 * Debounced search input — design.md §7.3. Plain debounce via
 * setTimeout/clearTimeout (no lodash — rules.md §3.2 prefers native APIs).
 * Pass a stable `onSearch` (e.g. a `useState` setter) so the debounce timer
 * doesn't reset on every parent re-render.
 */
export function SearchBar({ onSearch, placeholder = 'Search manga…' }: SearchBarProps) {
  const [value, setValue] = useState('');

  useEffect(() => {
    const timeout = setTimeout(() => onSearch(value.trim()), DEBOUNCE_MS);
    return () => clearTimeout(timeout);
  }, [value, onSearch]);

  return (
    <div className="relative">
      <Search
        aria-hidden
        size={18}
        className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-gray-500"
      />
      <input
        type="search"
        value={value}
        onChange={(event) => setValue(event.target.value)}
        placeholder={placeholder}
        aria-label="Search manga"
        className="h-10 w-full rounded-md border border-gray-300 bg-white pl-10 pr-3 text-base text-gray-900 transition-colors placeholder:text-gray-500 focus-visible:border-blue-600 dark:border-gray-700 dark:bg-gray-900 dark:text-gray-50"
      />
    </div>
  );
}
