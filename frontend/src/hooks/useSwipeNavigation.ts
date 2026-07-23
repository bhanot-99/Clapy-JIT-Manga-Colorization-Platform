'use client';

import { useRef } from 'react';

export interface UseSwipeNavigationOptions {
  onSwipeLeft: () => void;
  onSwipeRight: () => void;
  /** Minimum horizontal travel (px) before a gesture counts as a swipe, not a tap/scroll. */
  threshold?: number;
}

export interface SwipeHandlers {
  onPointerDown: (event: React.PointerEvent) => void;
  onPointerUp: (event: React.PointerEvent) => void;
}

const DEFAULT_THRESHOLD = 48;

/**
 * Horizontal swipe-to-navigate for touch devices (P8.15, F-5.1). Pointer
 * Events, not separate mouse/touch listeners — same API this codebase
 * already uses for `ColorizeDemo`'s drag gesture. Left swipe (finger moves
 * right-to-left) reads as "next page," matching this being a left-to-right
 * reading direction reader; right swipe reads as "prev."
 */
export function useSwipeNavigation({
  onSwipeLeft,
  onSwipeRight,
  threshold = DEFAULT_THRESHOLD,
}: UseSwipeNavigationOptions): SwipeHandlers {
  const startX = useRef<number | null>(null);

  return {
    onPointerDown: (event) => {
      startX.current = event.clientX;
    },
    onPointerUp: (event) => {
      if (startX.current === null) return;
      const delta = event.clientX - startX.current;
      startX.current = null;
      if (Math.abs(delta) < threshold) return;
      if (delta < 0) onSwipeLeft();
      else onSwipeRight();
    },
  };
}
