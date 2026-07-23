'use client';

import { useEffect } from 'react';

export interface UseKeyboardShortcutsOptions {
  onNext: () => void;
  onPrev: () => void;
}

function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return target.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName);
}

/**
 * Arrow-key / Space page navigation for the reader (P8.16, F-5.1). Ignored
 * while focus is on a form field (defensive — the reader has none today,
 * but a future search/jump-to-page input shouldn't have every keystroke
 * hijacked). Space/ArrowRight both mean "next," matching the two most
 * common manga-reader conventions rather than picking just one.
 */
export function useKeyboardShortcuts({ onNext, onPrev }: UseKeyboardShortcutsOptions): void {
  useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      if (isEditableTarget(event.target)) return;

      if (event.key === 'ArrowRight' || event.key === ' ') {
        event.preventDefault();
        onNext();
      } else if (event.key === 'ArrowLeft') {
        event.preventDefault();
        onPrev();
      }
    }

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [onNext, onPrev]);
}
