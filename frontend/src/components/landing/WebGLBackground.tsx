'use client';

import { useEffect, useRef } from 'react';
import * as THREE from 'three';

import { prefersReducedMotion, supportsWebGL } from '@/lib/motion';

const VERTEX_SHADER = /* glsl */ `
  varying vec2 vUv;
  void main() {
    vUv = uv;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`;

// Cheap sine-based flow field blending three theme colors, read live from CSS
// custom properties — re-tints automatically with any future palette change.
// No noise-texture dependency, keeps this file self-contained.
const FRAGMENT_SHADER = /* glsl */ `
  uniform float uTime;
  uniform vec3 uColorA;
  uniform vec3 uColorB;
  uniform vec3 uColorC;
  varying vec2 vUv;

  void main() {
    float t = uTime * 0.05;
    float flow = sin(vUv.x * 3.0 + t) * 0.5 + cos(vUv.y * 4.0 - t * 1.3) * 0.5;
    float mixA = smoothstep(-1.0, 1.0, flow);
    float mixB = smoothstep(-1.0, 1.0, sin(vUv.y * 2.0 + t * 0.7));

    vec3 color = mix(uColorA, uColorB, mixA);
    color = mix(color, uColorC, mixB * 0.25);

    gl_FragColor = vec4(color, 1.0);
  }
`;

/** Reads a `--color-*` CSS custom property (space-separated "r g b") as a THREE.Color. */
function readCssColor(varName: string): THREE.Color {
  const raw = getComputedStyle(document.documentElement).getPropertyValue(varName).trim();
  const [r, g, b] = raw.split(/\s+/).map((n) => Number(n) / 255);
  return new THREE.Color(r || 0, g || 0, b || 0);
}

/**
 * Ambient shader background for the Landing hero (design.md §5.5).
 * Paused off-screen via IntersectionObserver; skipped entirely (static CSS
 * gradient fallback stays visible) under reduced-motion or no WebGL support.
 */
export function WebGLBackground() {
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const container = containerRef.current;
    if (!container || prefersReducedMotion() || !supportsWebGL()) return;

    const canvas = document.createElement('canvas');
    container.appendChild(canvas);

    const renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));

    const scene = new THREE.Scene();
    const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);

    const uniforms = {
      uTime: { value: 0 },
      uColorA: { value: readCssColor('--color-paper') },
      uColorB: { value: readCssColor('--color-accent-soft') },
      uColorC: { value: readCssColor('--color-marker') },
    };

    const material = new THREE.ShaderMaterial({
      vertexShader: VERTEX_SHADER,
      fragmentShader: FRAGMENT_SHADER,
      uniforms,
    });
    const geometry = new THREE.PlaneGeometry(2, 2);
    const mesh = new THREE.Mesh(geometry, material);
    scene.add(mesh);

    function resize() {
      const { clientWidth, clientHeight } = container as HTMLDivElement;
      renderer.setSize(clientWidth, clientHeight);
    }
    resize();
    window.addEventListener('resize', resize);

    let animationFrameId: number | null = null;
    let running = false;

    function renderLoop(time: number) {
      uniforms.uTime.value = time * 0.001;
      renderer.render(scene, camera);
      if (running) animationFrameId = requestAnimationFrame(renderLoop);
    }
    function start() {
      if (running) return;
      running = true;
      animationFrameId = requestAnimationFrame(renderLoop);
    }
    function stop() {
      running = false;
      if (animationFrameId !== null) cancelAnimationFrame(animationFrameId);
    }

    const observer = new IntersectionObserver(([entry]) => {
      if (entry?.isIntersecting) start();
      else stop();
    });
    observer.observe(container);

    return () => {
      stop();
      observer.disconnect();
      window.removeEventListener('resize', resize);
      geometry.dispose();
      material.dispose();
      renderer.dispose();
      container.removeChild(canvas);
    };
  }, []);

  return (
    <div ref={containerRef} className="absolute inset-0 -z-10 overflow-hidden">
      {/* Static fallback — always rendered underneath; the canvas above covers it once WebGL mounts. */}
      <div className="absolute inset-0 bg-gradient-to-br from-paper via-accent-soft/40 to-paper" />
    </div>
  );
}
