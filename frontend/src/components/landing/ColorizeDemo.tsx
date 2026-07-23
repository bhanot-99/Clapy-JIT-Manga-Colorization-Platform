'use client';

import { useEffect, useRef, useState } from 'react';
import type { PointerEvent as ReactPointerEvent } from 'react';

import { PanelArt } from '@/components/shared/PanelArt';
import { prefersReducedMotion } from '@/lib/motion';

const MIN_SEAM = 2;
const MAX_SEAM = 98;

/**
 * The signature colorization moment — design.md v4 §5.2. Two identical
 * `<PanelArt>` layers stack (color base, grayscale copy clipped by a
 * `--marker` seam); a draggable grip lets visitors scrub B&W ⇄ color by
 * hand, and a GSAP timeline auto-sweeps the seam left-to-right and back on
 * loop until the visitor takes over. Auto-sweep never resumes after a drag —
 * once a visitor's hand is on it, it stays theirs for this mount.
 */
export function ColorizeDemo() {
  const demoRef = useRef<HTMLDivElement>(null);
  const timelineRef = useRef<{ kill: () => void } | null>(null);
  const draggingRef = useRef(false);
  const [pct, setPct] = useState(52);

  function setSeam(value: number) {
    const clamped = Math.max(MIN_SEAM, Math.min(MAX_SEAM, value));
    demoRef.current?.style.setProperty('--seam', `${clamped}%`);
    setPct(Math.round(clamped));
  }

  useEffect(() => {
    let cancelled = false;
    if (prefersReducedMotion()) {
      // Deliberate one-time client-only override — `prefersReducedMotion()`
      // reads `window.matchMedia`, unavailable during SSR, so this can't be
      // a lazy `useState` initializer (same bridging pattern as ThemeToggle).
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setSeam(100); // reduced motion: show fully colored, no sweep
      return;
    }
    import('gsap').then(({ gsap }) => {
      if (cancelled || draggingRef.current) return;
      const state = { p: 8 };
      const update = () => {
        if (!draggingRef.current) setSeam(state.p);
      };
      const tl = gsap.timeline({ repeat: -1 });
      tl.set(state, { p: 8 })
        .call(update)
        .to(state, { p: 96, duration: 1.9, ease: 'power2.inOut', onUpdate: update })
        .to({}, { duration: 1.0 })
        .to(state, { p: 8, duration: 1.2, ease: 'power2.inOut', onUpdate: update })
        .to({}, { duration: 0.5 });
      timelineRef.current = tl;
    });
    return () => {
      cancelled = true;
      timelineRef.current?.kill();
    };
  }, []);

  function handlePointerDown(event: ReactPointerEvent<HTMLDivElement>) {
    draggingRef.current = true;
    timelineRef.current?.kill();
    event.currentTarget.setPointerCapture(event.pointerId);
    updateFromPointer(event.clientX);
  }

  function handlePointerMove(event: ReactPointerEvent<HTMLDivElement>) {
    if (!draggingRef.current) return;
    updateFromPointer(event.clientX);
  }

  function handlePointerUp() {
    draggingRef.current = false;
  }

  function updateFromPointer(clientX: number) {
    const rect = demoRef.current?.getBoundingClientRect();
    if (!rect) return;
    setSeam(((clientX - rect.left) / rect.width) * 100);
  }

  return (
    <div
      ref={demoRef}
      style={{ ['--seam' as string]: '52%' }}
      className="relative aspect-[4/5] select-none overflow-hidden border-brut border-ink bg-[#0c0c0c] shadow-brut-lg"
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
      onPointerCancel={handlePointerUp}
    >
      <div className="absolute left-3.5 top-3.5 z-[6] flex items-center gap-2 border-2 border-[#0c0c0c] bg-marker px-2.5 py-1.5 font-mono text-[0.66rem] font-bold uppercase tracking-[0.12em] text-[#0c0c0c]">
        <span className="h-[7px] w-[7px] animate-live rounded-full bg-[#0c0c0c]" />
        Colorizing
      </div>

      {/* color layer (bottom) */}
      <div className="absolute inset-0">
        <PanelArt themeIndex={0} />
      </div>
      {/* gray layer clipped by seam (top) */}
      <div className="absolute inset-0" style={{ clipPath: 'inset(0 0 0 var(--seam))' }}>
        <PanelArt themeIndex={0} grayscale />
      </div>

      <div
        className="absolute bottom-0 top-0 z-[5] w-0 -translate-x-px cursor-ew-resize"
        style={{ left: 'var(--seam)' }}
      >
        <div className="absolute bottom-0 left-0 top-0 w-[3px] bg-marker shadow-[0_0_18px_var(--marker)]" />
        <div className="absolute left-0 top-1/2 flex h-[38px] w-[38px] -translate-x-1/2 -translate-y-1/2 items-center justify-center border-2 border-[#0c0c0c] bg-marker shadow-[4px_4px_0_rgba(0,0,0,0.5)]">
          <span className="text-[1.1rem] font-bold text-[#0c0c0c]">⇆</span>
        </div>
      </div>

      <div className="absolute inset-x-0 bottom-0 z-[6] flex justify-between border-t-2 border-marker bg-[rgba(12,12,12,0.86)] px-3.5 py-[9px] font-mono text-[0.66rem] uppercase tracking-[0.08em] text-[#f3efe4]">
        <span>PANEL_004.jpg</span>
        <span>{pct}% COLOR</span>
      </div>
    </div>
  );
}
