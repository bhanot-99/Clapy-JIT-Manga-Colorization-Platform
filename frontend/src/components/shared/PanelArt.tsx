import { useId } from 'react';

import { cn } from '@/lib/cn';

export interface PanelTheme {
  sky: string;
  accent: string;
  pop: string;
  deep: string;
}

/**
 * The six recurring palettes used across covers/thumbs/demo panels —
 * design.md v4 §7.6 `<PanelArt>`. Deterministic, not random, so a given
 * manga always renders the same art (mirrors the backend's own
 * `md5(anime_id:chapter:page:panel)` determinism invariant — see
 * Architecture.md's "Determinism" point — just for a client-side mock).
 */
export const PANEL_THEMES: PanelTheme[] = [
  { sky: '#5B2EFF', accent: '#FF3B6B', pop: '#FFC400', deep: '#0FB6C4' },
  { sky: '#0FB6C4', accent: '#FF4A1C', pop: '#FFD23F', deep: '#5B2EFF' },
  { sky: '#FF3B6B', accent: '#5B2EFF', pop: '#0FB6C4', deep: '#131211' },
  { sky: '#FFC400', accent: '#FF3B6B', pop: '#5B2EFF', deep: '#0FB6C4' },
  { sky: '#0c0c2a', accent: '#0FB6C4', pop: '#FF3B6B', deep: '#5B2EFF' },
  { sky: '#5B2EFF', accent: '#FFC400', pop: '#FF3B6B', deep: '#0c0c14' },
];

const WORDS = ['BLOOM', 'SURGE', 'ECHO', 'FLARE', 'DRIFT', 'PULSE'];

export function themeForIndex(index: number): PanelTheme {
  return PANEL_THEMES[index % PANEL_THEMES.length];
}

/** Stable per-id index (sum-of-char-codes hash) — same id always draws the same art. */
export function themeIndexForId(id: string): number {
  let sum = 0;
  for (let i = 0; i < id.length; i += 1) sum += id.charCodeAt(i);
  return sum % PANEL_THEMES.length;
}

function wordForIndex(index: number): string {
  return WORDS[index % WORDS.length];
}

/** 26 lines radiating from the disc — original, non-IP stylized "speed lines". */
function SpeedLines() {
  const lines = Array.from({ length: 26 }, (_, i) => {
    const a = (i / 26) * Math.PI * 2;
    const x1 = 200 + Math.cos(a) * 60;
    const y1 = 150 + Math.sin(a) * 60;
    const x2 = 200 + Math.cos(a) * 300;
    const y2 = 150 + Math.sin(a) * 300;
    return (
      <line key={i} x1={x1.toFixed(1)} y1={y1.toFixed(1)} x2={x2.toFixed(1)} y2={y2.toFixed(1)} />
    );
  });
  return (
    <g stroke="#ffffff" strokeOpacity="0.28" strokeWidth="2">
      {lines}
    </g>
  );
}

export interface PanelArtProps {
  /** Index into PANEL_THEMES/WORDS — pass the manga's stable position/hash. */
  themeIndex?: number;
  theme?: PanelTheme;
  grayscale?: boolean;
  className?: string;
}

/**
 * Original generative "manga panel" SVG art — design.md v4 §7.6. No real
 * manga/anime IP; a skyline + leaping silhouette + onomatopoeia, in one of
 * six CMYK-flavored palettes. Used for every cover, thumb, hero demo panel,
 * and reader page in this mock-data phase — swapped for real cover art once
 * the backend ships `/manga/{id}/cover`.
 */
export function PanelArt({ themeIndex = 0, theme, grayscale = false, className }: PanelArtProps) {
  const t = theme ?? themeForIndex(themeIndex);
  const word = wordForIndex(themeIndex);
  const uid = useId().replace(/[^a-zA-Z0-9]/g, '');
  const gradSky = `g1-${uid}`;
  const gradPop = `g2-${uid}`;

  return (
    <svg
      viewBox="0 0 400 500"
      preserveAspectRatio="xMidYMid slice"
      className={cn('block h-full w-full', grayscale && 'contrast-[1.05] grayscale', className)}
      aria-hidden
    >
      <defs>
        <radialGradient id={gradSky} cx="50%" cy="34%" r="70%">
          <stop offset="0%" stopColor={t.sky} />
          <stop offset="60%" stopColor={t.deep} />
          <stop offset="100%" stopColor="#0c0c14" />
        </radialGradient>
        <linearGradient id={gradPop} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor={t.pop} />
          <stop offset="1" stopColor={t.accent} />
        </linearGradient>
      </defs>
      <rect width="400" height="500" fill={`url(#${gradSky})`} />
      <SpeedLines />
      <circle cx="200" cy="150" r="72" fill={`url(#${gradPop})`} />
      <circle cx="200" cy="150" r="72" fill="none" stroke="#0c0c0c" strokeWidth="4" />
      <g fill="#0c0c14" stroke="#0c0c0c" strokeWidth="3">
        <rect x="20" y="300" width="46" height="200" />
        <rect x="70" y="250" width="38" height="250" />
        <rect x="112" y="330" width="52" height="170" />
        <rect x="240" y="270" width="42" height="230" />
        <rect x="286" y="320" width="48" height="180" />
        <rect x="338" y="240" width="42" height="260" />
      </g>
      <g fill={t.pop}>
        <rect x="30" y="316" width="8" height="10" />
        <rect x="46" y="340" width="8" height="10" />
        <rect x="80" y="270" width="8" height="10" />
        <rect x="92" y="300" width="8" height="10" />
        <rect x="250" y="290" width="8" height="10" />
        <rect x="264" y="330" width="8" height="10" />
        <rect x="348" y="260" width="8" height="10" />
        <rect x="362" y="300" width="8" height="10" />
      </g>
      <g transform="translate(158,250)" fill="#0c0c0c" stroke="#0c0c0c" strokeWidth="2">
        <path d="M40 20 q14 -6 22 6 q4 10 -6 16 q-4 3 -2 10 l10 40 q2 10 -8 14 l-14 6 -6 -4 8 -20 -18 -30 -18 26 -14 -4 20 -40 q-6 -20 8 -30 q10 -8 22 -6 z" />
        <circle cx="46" cy="10" r="12" />
      </g>
      <path
        d="M198 262 q30 -6 44 10"
        fill="none"
        stroke={t.accent}
        strokeWidth="5"
        strokeLinecap="round"
      />
      <g transform="translate(60,410) rotate(-6)">
        <text
          x="0"
          y="0"
          fontFamily="Archivo, sans-serif"
          fontWeight="900"
          fontSize="66"
          fill={t.pop}
          stroke="#0c0c0c"
          strokeWidth="3"
          letterSpacing="-2"
        >
          {word}
        </text>
      </g>
    </svg>
  );
}
