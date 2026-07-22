/**
 * Shared premium-motion helpers (design.md §5.5, Landing/Auth only).
 * Import GSAP plugins from here rather than ad-hoc in each component so
 * `CustomEase` is registered exactly once per page load.
 */
import { gsap } from 'gsap';
import { CustomEase } from 'gsap/CustomEase';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { SplitText } from 'gsap/SplitText';

let registered = false;

/** The same curves as design.md §5.1's CSS transitions, just as GSAP eases. */
export const EASE_DECEL = 'clapy-decel';
export const EASE_ACCEL = 'clapy-accel';

/** Registers GSAP plugins + the shared eases exactly once. Safe to call repeatedly. */
export function registerGsap(): typeof gsap {
  if (!registered) {
    gsap.registerPlugin(ScrollTrigger, SplitText, CustomEase);
    CustomEase.create(EASE_DECEL, '0.16, 1, 0.3, 1');
    CustomEase.create(EASE_ACCEL, '0.7, 0, 0.84, 0');
    registered = true;
  }
  return gsap;
}

export { ScrollTrigger, SplitText };

/** Non-hook reduced-motion check, for use in imperative GSAP/Three/Lenis setup outside React. */
export function prefersReducedMotion(): boolean {
  if (typeof window === 'undefined') return true;
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

/** True when the browser can create a WebGL context — gates the Three.js background. */
export function supportsWebGL(): boolean {
  if (typeof window === 'undefined') return false;
  try {
    const canvas = document.createElement('canvas');
    return Boolean(
      window.WebGLRenderingContext &&
      (canvas.getContext('webgl') || canvas.getContext('experimental-webgl')),
    );
  } catch {
    return false;
  }
}
