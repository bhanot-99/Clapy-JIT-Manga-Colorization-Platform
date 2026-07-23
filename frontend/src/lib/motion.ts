/**
 * Motion constants + GSAP setup — design.md v4 §5.1. Centralized so every
 * component uses the same easing curves rather than each hand-rolling one.
 */
export const EASE = 'cubic-bezier(0.16,1,0.3,1)'; // entrances (decel)
export const ACCEL = 'cubic-bezier(0.7,0,0.84,0)'; // exits (accel)

export const DURATION = {
  fast: 0.15,
  base: 0.25,
  slow: 0.45,
} as const;

/** SSR-safe: `window.matchMedia` doesn't exist during server render. */
export function prefersReducedMotion(): boolean {
  if (typeof window === 'undefined') return false;
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

export function prefersFinePointer(): boolean {
  if (typeof window === 'undefined') return false;
  return window.matchMedia('(pointer: fine)').matches;
}

let gsapRegistered = false;

/**
 * Registers ScrollTrigger + Draggable exactly once. GSAP's plugins throw if
 * `window` doesn't exist, so this must only ever run from a `useEffect`/
 * `useLayoutEffect` (client-only), never at module scope.
 */
export async function registerGsapPlugins() {
  if (gsapRegistered) return;
  const [{ gsap }, { ScrollTrigger }, { Draggable }] = await Promise.all([
    import('gsap'),
    import('gsap/ScrollTrigger'),
    import('gsap/Draggable'),
  ]);
  gsap.registerPlugin(ScrollTrigger, Draggable);
  gsapRegistered = true;
  return { gsap, ScrollTrigger, Draggable };
}
