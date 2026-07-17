# Design System — Neural Palette

> **Project Codename:** Neural Palette (working directory: `CLAPY`)
> **Document Status:** v1.0 — Foundation
> **Last Updated:** July 2026

This document defines the **UI/UX foundations** for the frontend. The aesthetic must communicate: *intelligent, fast, manga-native, slightly futuristic but warm.*

---

## 1. Brand Personality

| Attribute | We Are | We Are Not |
|---|---|---|
| **Tone** | Intelligent, playful, manga-native. | Corporate, sterile, gimmicky. |
| **Pace** | Fast, decisive, responsive. | Lazy, sluggish, over-animated. |
| **Visual** | High contrast, inky blacks, paper whites, accent neon. | Flat, washed-out, generic SaaS. |
| **Voice** | "Color arrives in a blink" not "Please wait while we process your request." | — |

---

## 2. Color Palette

### 2.1 Brand Colors

| Token | Light Mode | Dark Mode | Usage |
|---|---|---|---|
| `--color-ink-900` | `#0E0E12` | `#F5F5F7` | Primary text, headings. |
| `--color-ink-700` | `#2A2A33` | `#C7C7CC` | Body text. |
| `--color-ink-500` | `#6B6B78` | `#8E8E93` | Secondary text, captions. |
| `--color-ink-300` | `#C5C5D0` | `#3A3A40` | Borders, dividers. |
| `--color-paper` | `#FAFAF7` | `#13131A` | Page background. |
| `--color-paper-elevated` | `#FFFFFF` | `#1C1C24` | Card background. |
| `--color-accent` | `#7C5CFF` | `#9D85FF` | Primary CTA, links, focus. |
| `--color-accent-hover` | `#6648E8` | `#B8A4FF` | Hover state. |
| `--color-accent-soft` | `#EDE7FF` | `#2A2347` | Tints, badges. |
| `--color-marker` | `#FF6B6B` | `#FF8585` | "Colorizing…" indicator, alerts. |
| `--color-success` | `#22C55E` | `#4ADE80` | Success states. |
| `--color-warning` | `#F59E0B` | `#FBBF24` | Warning states. |
| `--color-danger` | `#EF4444` | `#F87171` | Error states. |

### 2.2 Accent Philosophy

- **Primary accent (`#7C5CFF`)** is a refined violet — it sits between "AI tech" and "ink wash," referencing the project's mood without being generic-purple.
- **`--color-marker` (`#FF6B6B`)** is reserved exclusively for the "colorizing now" indicator — it should *never* appear elsewhere. This makes the live-progress pulse unmistakable.

### 2.3 Color Usage Rules

1. **Backgrounds** are paper-toned (slight warm white in light, true-dark-blue in dark). Pure `#FFF` and `#000` are forbidden — they feel sterile and break the manga-print metaphor.
2. **Borders** use `--color-ink-300` at 1px; never thicker.
3. **Focus rings** use `--color-accent` at 3px with 2px offset.
4. **Text contrast** must meet WCAG AA (4.5:1 for body, 3:1 for large text).
5. **Dark mode** is the default — this is a power-user tool that will be used at night.

### 2.4 Tailwind Config Snippet

```ts
// tailwind.config.ts
import type { Config } from 'tailwindcss'

const config: Config = {
  content: ['./src/**/*.{ts,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        ink: {
          900: 'rgb(var(--color-ink-900) / <alpha-value>)',
          700: 'rgb(var(--color-ink-700) / <alpha-value>)',
          500: 'rgb(var(--color-ink-500) / <alpha-value>)',
          300: 'rgb(var(--color-ink-300) / <alpha-value>)',
        },
        paper: {
          DEFAULT: 'rgb(var(--color-paper) / <alpha-value>)',
          elevated: 'rgb(var(--color-paper-elevated) / <alpha-value>)',
        },
        accent: {
          DEFAULT: 'rgb(var(--color-accent) / <alpha-value>)',
          hover: 'rgb(var(--color-accent-hover) / <alpha-value>)',
          soft: 'rgb(var(--color-accent-soft) / <alpha-value>)',
        },
        marker: 'rgb(var(--color-marker) / <alpha-value>)',
      },
      // ... see typography section
    },
  },
  plugins: [require('@tailwindcss/forms'), require('@tailwindcss/typography')],
}
export default config
```

```css
/* globals.css */
:root {
  --color-ink-900: 14 14 18;
  --color-ink-700: 42 42 51;
  --color-ink-500: 107 107 120;
  --color-ink-300: 197 197 208;
  --color-paper: 250 250 247;
  --color-paper-elevated: 255 255 255;
  --color-accent: 124 92 255;
  --color-accent-hover: 102 72 232;
  --color-accent-soft: 237 231 255;
  --color-marker: 255 107 107;
}

.dark {
  --color-ink-900: 245 245 247;
  --color-ink-700: 199 199 204;
  --color-ink-500: 142 142 147;
  --color-ink-300: 58 58 64;
  --color-paper: 19 19 26;
  --color-paper-elevated: 28 28 36;
  --color-accent: 157 133 255;
  --color-accent-hover: 184 164 255;
  --color-accent-soft: 42 35 71;
  --color-marker: 255 133 133;
}
```

---

## 3. Typography

### 3.1 Font Stack

| Role | Font | Fallback | Source |
|---|---|---|---|
| **Display** | **Sora** | `system-ui, -apple-system, BlinkMacSystemFont, sans-serif` | Google Fonts |
| **Body** | **Inter** | same as above | Google Fonts |
| **Mono** | **JetBrains Mono** | `ui-monospace, SFMono-Regular, Menlo, monospace` | Google Fonts |
| **Manga Title (display only)** | **Zen Kaku Gothic New** | Inter | Google Fonts |

### 3.2 Why These Fonts

- **Sora** (display) — geometric, slightly futuristic, matches the "AI compute" theme without being cold.
- **Inter** (body) — neutral, hyper-readable at small sizes; de-facto modern web standard.
- **JetBrains Mono** (mono) — used for code, IDs, technical text.
- **Zen Kaku Gothic New** (manga titles) — Japanese-feeling sans, used ONLY for the title of a manga series in detail pages; never for UI chrome.

### 3.3 Type Scale

| Token | Size (rem) | Line Height | Weight | Usage |
|---|---|---|---|---|
| `text-display-2xl` | 4.5 | 1.05 | 700 | Hero headlines (landing). |
| `text-display-xl` | 3.5 | 1.1 | 700 | Page titles. |
| `text-display-lg` | 2.5 | 1.15 | 600 | Section headers. |
| `text-display-md` | 2.0 | 1.2 | 600 | Card titles. |
| `text-display-sm` | 1.5 | 1.3 | 600 | Sub-headings. |
| `text-body-lg` | 1.125 | 1.6 | 400 | Large body, intros. |
| `text-body` | 1.0 | 1.6 | 400 | Default body. |
| `text-body-sm` | 0.875 | 1.55 | 400 | Captions, metadata. |
| `text-caption` | 0.75 | 1.5 | 500 | Legal, footnotes. |
| `text-mono` | 0.875 | 1.5 | 400 | Code, IDs. |

### 3.4 Typography Rules

- **Body text** max-width: `72ch` (readability).
- **Manga titles** in detail views use `Zen Kaku Gothic New` at `text-display-md`, weight 700.
- **No font-weight below 400** anywhere.
- **Italic** only for citations and manga titles in body copy.
- **Letter-spacing** is `-0.01em` for display sizes ≥ `text-display-lg`; default elsewhere.
- **Numerals** use `font-feature-settings: "tnum"` in tables.

### 3.5 Tailwind Config (Typography)

```ts
// tailwind.config.ts
fontFamily: {
  display: ['Sora', 'system-ui', 'sans-serif'],
  body: ['Inter', 'system-ui', 'sans-serif'],
  mono: ['JetBrains Mono', 'ui-monospace', 'monospace'],
  manga: ['"Zen Kaku Gothic New"', 'Inter', 'sans-serif'],
},
fontSize: {
  'display-2xl': ['4.5rem', { lineHeight: '1.05', letterSpacing: '-0.02em' }],
  'display-xl':  ['3.5rem', { lineHeight: '1.1',  letterSpacing: '-0.02em' }],
  'display-lg':  ['2.5rem', { lineHeight: '1.15', letterSpacing: '-0.015em' }],
  'display-md':  ['2rem',   { lineHeight: '1.2',  letterSpacing: '-0.01em' }],
  'display-sm':  ['1.5rem', { lineHeight: '1.3' }],
  'body-lg':     ['1.125rem', { lineHeight: '1.6' }],
  'body':        ['1rem',   { lineHeight: '1.6' }],
  'body-sm':     ['0.875rem', { lineHeight: '1.55' }],
  'caption':     ['0.75rem', { lineHeight: '1.5' }],
},
```

---

## 4. Spacing & Layout

### 4.1 Spacing Scale

Tailwind's default 4px base is fine. We add semantic aliases:

| Token | Value | Use |
|---|---|---|
| `space-section` | 6rem (96px) | Between major page sections. |
| `space-block` | 3rem (48px) | Between content blocks. |
| `space-stack` | 1.5rem (24px) | Between stacked elements. |
| `space-inline` | 0.75rem (12px) | Between inline elements. |
| `space-tight` | 0.375rem (6px) | Tags, badges. |

### 4.2 Layout Grid

- **Container max-width:** 1280px (catalog) / 768px (reader).
- **Reader column:** Single column, max-width 720px, centered. White margin on both sides; the manga pages breathe.
- **Catalog grid:** `grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6`.
- **Page padding:** `px-4 sm:px-6 lg:px-8`.

### 4.3 Radii

| Token | Value | Use |
|---|---|---|
| `rounded-sm` | 4px | Tags, small chips. |
| `rounded-md` | 8px | Inputs, buttons. |
| `rounded-lg` | 12px | Cards. |
| `rounded-xl` | 16px | Modal, dialog. |
| `rounded-full` | 9999px | Avatars, pill buttons. |

### 4.4 Shadows

Avoid heavy shadows. We're a paper-toned app.

| Token | Value | Use |
|---|---|---|
| `shadow-paper` | `0 1px 2px rgb(0 0 0 / 0.04), 0 1px 1px rgb(0 0 0 / 0.02)` | Card default. |
| `shadow-lift` | `0 4px 12px rgb(0 0 0 / 0.06)` | Card hover. |
| `shadow-modal` | `0 12px 32px rgb(0 0 0 / 0.12)` | Dialog. |

---

## 5. Motion

### 5.1 Principles

- **Fast and intentional.** No bouncy springs. No long fades.
- **Easing:** `cubic-bezier(0.16, 1, 0.3, 1)` (a "decel") for entrances; `cubic-bezier(0.7, 0, 0.84, 0)` (an "accel") for exits.
- **Duration scale:**
  - `motion-instant` — 0ms (state changes, no animation).
  - `motion-fast` — 150ms (hover, color swap).
  - `motion-base` — 250ms (component enter/exit).
  - `motion-slow` — 400ms (modal open, page transition).
- **No animation longer than 500ms** — feels laggy.

### 5.2 The Colorization Moment

The most important motion in the product:

```
B&W image (full opacity)         Colorized image
       │                                │
       ▼                                ▼
   ◢█████████◣                     ◢█████████◣
   █ progress █   →  fade out  →   █  colored  █
   ◥█████████◤                     ◥█████████◤
       250ms                          250ms
       + 100ms cross-fade overlap
```

- The B&W image fades to 0 opacity over 250ms while the colorized image fades in from 0 to 1.
- A 2px `--color-marker` line at the bottom of the B&W image shows progress (indeterminate shimmer).
- Total perceived duration: ~350ms. Feels instant.

### 5.3 Skeleton Loader

- Paper-colored rectangles with a 1.5s linear shimmer (left to right, `--color-ink-300` at 30% alpha).
- The shimmer is subtle — *ink bleeding through paper*, not a flashy skeleton.

### 5.4 Reduced Motion

Respect `prefers-reduced-motion`: replace all transitions with `motion-instant`. The colorization moment becomes an instant swap.

```css
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: 0ms !important;
    transition-duration: 0ms !important;
  }
}
```

---

## 6. Iconography

- **Library:** `lucide-react`. Lightweight, tree-shakable, 1000+ icons, MIT license.
- **Stroke width:** 1.5 (matches our thin-bordered aesthetic).
- **Default size:** 20px (inline), 24px (UI chrome), 16px (compact).
- **No emoji in UI chrome.** Emoji are fine in body copy if used sparingly.

---

## 7. Component Library (Frontend)

The frontend should ship its own minimal, typed component set. No Material-UI, no Chakra, no shadcn wholesale — we own our aesthetic.

### 7.1 Core Primitives

| Component | Purpose | Key Props |
|---|---|---|
| `<Button>` | Primary action | `variant: 'primary' | 'secondary' | 'ghost' | 'danger'`, `size`, `loading` |
| `<IconButton>` | Icon-only | `icon`, `aria-label` |
| `<Card>` | Container | `elevated`, `interactive` |
| `<Input>` | Text input | `label`, `error`, `hint` |
| `<Spinner>` | Loading | `size`, `label` (sr-only) |
| `<Badge>` | Tag/chip | `tone: 'accent' | 'neutral' | 'marker' | 'success'` |
| `<Modal>` | Dialog | `open`, `onClose`, `title` |
| `<Toast>` | Notification | `tone`, `title`, `description` |
| `<Tooltip>` | Hint | `content`, `placement` |
| `<Skeleton>` | Loader block | `width`, `height`, `rounded` |

### 7.2 Reader-Specific

| Component | Purpose |
|---|---|
| `<PageView>` | One B&W → colorized page; handles swap. |
| `<SkeletonPage>` | B&W placeholder + "Colorizing…" badge. |
| `<LookaheadIndicator>` | Subtle "Next chapter ready" pill. |
| `<ReaderChrome>` | Header, footer, controls overlay. |
| `<ProgressBar>` | Reading progress (page N of M). |

### 7.3 Catalog-Specific

| Component | Purpose |
|---|---|
| `<MangaCard>` | Cover, title, episode count, status. |
| `<SearchBar>` | Debounced input with suggestions. |
| `<FilterChips>` | Genre, status, year filters. |

---

## 8. Layouts

### 8.1 Landing Page (`/`)

```
┌─────────────────────────────────────────────────┐
│  Header: Logo · Catalog · About · [Login]       │
├─────────────────────────────────────────────────┤
│                                                 │
│         HERO                                    │
│         "Color arrives in a blink."             │
│         [Try a chapter →]                       │
│         (Sora, 4.5rem, 700)                     │
│                                                 │
│         (subtle B&W → color animated demo)      │
│                                                 │
├─────────────────────────────────────────────────┤
│  Featured series (3 MangaCards)                 │
├─────────────────────────────────────────────────┤
│  How it works (3 steps, icons + copy)           │
├─────────────────────────────────────────────────┤
│  Footer                                         │
└─────────────────────────────────────────────────┘
```

### 8.2 Catalog (`/catalog`)

```
┌─────────────────────────────────────────────────┐
│  Header                                         │
├─────────────────────────────────────────────────┤
│  SearchBar          FilterChips                 │
├─────────────────────────────────────────────────┤
│  ┌────┐ ┌────┐ ┌────┐ ┌────┐ ┌────┐ ┌────┐    │
│  │Card│ │Card│ │Card│ │Card│ │Card│ │Card│    │
│  └────┘ └────┘ └────┘ └────┘ └────┘ └────┘    │
│  ┌────┐ ┌────┐ ┌────┐ ┌────┐                   │
│  │Card│ │Card│ │Card│ │Card│                   │
│  └────┘ └────┘ └────┘ └────┘                   │
└─────────────────────────────────────────────────┘
```

### 8.3 Reader (`/read/[id]/[chapter]`)

```
┌─────────────────────────────────────────────────┐
│  ReaderChrome (top, semi-transparent)           │
│  ← Back to {manga title}    Chapter 5 of 24 ▾   │
├─────────────────────────────────────────────────┤
│                                                 │
│  ┌─────────────────────────────────────────┐    │
│  │  PageView (B&W initially)               │    │
│  │  ↓ cross-fades to colorized             │    │
│  │  + SkeletonPage below for next page     │    │
│  └─────────────────────────────────────────┘    │
│                                                 │
│  Page 3 / 18                                   │
│  [← Prev]                          [Next →]    │
│                                                 │
│  LookaheadIndicator (if next ch ready)          │
└─────────────────────────────────────────────────┘
```

---

## 9. Accessibility

- **WCAG 2.1 AA** is the floor.
- All images have `alt`.
- All interactive elements reachable by keyboard.
- Focus rings always visible (3px accent).
- Color is never the only signal (icons + text accompany).
- `prefers-reduced-motion` respected.
- Live regions for WebSocket updates (`aria-live="polite"` on the "colorized" event).
- Reader supports screen-reader mode (text-only chapter list, no images).

---

## 10. Responsive Breakpoints

| Token | Min Width | Use |
|---|---|---|
| `sm` | 640px | Phone landscape, large phone portrait. |
| `md` | 768px | Tablet portrait. |
| `lg` | 1024px | Tablet landscape, small laptop. |
| `xl` | 1280px | Desktop. |
| `2xl` | 1536px | Wide desktop. |

The reader is the most fluid — single column at all sizes, max-width 720px.

---

## 11. What We Will NOT Build (UI)

| Idea | Why Not |
|---|---|
| Custom 3D page-flip animation | Distracts from reading; performance hit. |
| Background music player | Scope creep; out-of-scope for v1. |
| Comic-panel-zoom modal | Nice-to-have; not v1. |
| Reader night-mode auto-detection | Manual toggle is enough. |
| Built-in manga community comments | Out-of-scope; we are a renderer. |

---

## 12. Design Tokens at a Glance

```yaml
# Single source of truth (mirrored in tailwind.config.ts)
brand:
  accent: "#7C5CFF"
  marker: "#FF6B6B"
  paper: "#FAFAF7"
  ink: "#0E0E12"

type:
  display: Sora
  body: Inter
  mono: JetBrains Mono
  manga: Zen Kaku Gothic New

motion:
  fast: 150ms
  base: 250ms
  slow: 400ms
  ease: cubic-bezier(0.16, 1, 0.3, 1)
```

---

*Design is iterative. This v1 sets the foundation. Update as the product evolves.*
