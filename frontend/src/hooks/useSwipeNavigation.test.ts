import { renderHook } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { useSwipeNavigation } from './useSwipeNavigation';

function pointerEvent(clientX: number) {
  return { clientX } as React.PointerEvent;
}

describe('useSwipeNavigation', () => {
  it('calls onSwipeLeft when the pointer travels left past the threshold', () => {
    const onSwipeLeft = vi.fn();
    const onSwipeRight = vi.fn();
    const { result } = renderHook(() => useSwipeNavigation({ onSwipeLeft, onSwipeRight }));

    result.current.onPointerDown(pointerEvent(300));
    result.current.onPointerUp(pointerEvent(200));

    expect(onSwipeLeft).toHaveBeenCalledTimes(1);
    expect(onSwipeRight).not.toHaveBeenCalled();
  });

  it('calls onSwipeRight when the pointer travels right past the threshold', () => {
    const onSwipeLeft = vi.fn();
    const onSwipeRight = vi.fn();
    const { result } = renderHook(() => useSwipeNavigation({ onSwipeLeft, onSwipeRight }));

    result.current.onPointerDown(pointerEvent(100));
    result.current.onPointerUp(pointerEvent(200));

    expect(onSwipeRight).toHaveBeenCalledTimes(1);
    expect(onSwipeLeft).not.toHaveBeenCalled();
  });

  it('ignores small movements below the threshold (a tap, not a swipe)', () => {
    const onSwipeLeft = vi.fn();
    const onSwipeRight = vi.fn();
    const { result } = renderHook(() => useSwipeNavigation({ onSwipeLeft, onSwipeRight }));

    result.current.onPointerDown(pointerEvent(100));
    result.current.onPointerUp(pointerEvent(110));

    expect(onSwipeLeft).not.toHaveBeenCalled();
    expect(onSwipeRight).not.toHaveBeenCalled();
  });

  it('ignores a pointerup with no matching pointerdown', () => {
    const onSwipeLeft = vi.fn();
    const onSwipeRight = vi.fn();
    const { result } = renderHook(() => useSwipeNavigation({ onSwipeLeft, onSwipeRight }));

    result.current.onPointerUp(pointerEvent(500));

    expect(onSwipeLeft).not.toHaveBeenCalled();
    expect(onSwipeRight).not.toHaveBeenCalled();
  });
});
