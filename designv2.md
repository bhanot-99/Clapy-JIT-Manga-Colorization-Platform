# Design System — Neural Palette

> **Project Codename:** Neural Palette (working directory: `CLAPY`)
> **Document Status:** v3.0 — Brutalist ("Ink goes in, color comes out")
> **Last Updated:** July 2026

This document defines the **UI/UX foundations** for the frontend. v3 retires
the restrained, Linear/Vercel-adjacent dark register of v2 in favor of a
**neo-brutalist** system: heavy ink borders, hard offset shadows, expressive
industrial type, and an exposed structural grid — while the product itself is
unchanged (AI middleware that colorizes manga in real time).

The single organizing idea: **the interface is raw black-and-white manga, and
color detonates only where the product's magic fires.** Stark ink-on-bone
brutalism *is* the uncolorized page; saturated color is deployed with
discipline — on the colorization reveal, the live "colorizing" indicator, and
as a reward for interaction — never as decoration. This keeps the palette
tight (the opposite of "rainbow AI slop") while making color mean something.

The aesthetic must communicate: *confident, loud, physical, fast.*

---

## 1. Brand Personality

| Attribute | We Are | We Are Not |
|---|---|---|
| **Tone** | Confident, blunt, physical. Structure is worn on the outside. | Corporate, soft, apologetic. |
| **Pace** | Fast, decisive, tactile. Things *press* and *snap*. | Sluggish, floaty, over-eased. |
| **Visual** | High-contrast ink-on-bone, heavy borders, hard shadows, one violet accent, color reserved for product magic. | Washed-out, gradient-soup, glow-everywhere, rainbow. |
| **Voice** | "Ink goes in. Color comes out." / "Color arrives in a blink." | "Please wait while we process your request." |

---

## 2. Color Palette

### 2.1 Brand Colors

Dark mode is the **default** (power tool, night reading). The neutral system
is a warm **ink/bone** pair; color is a small, meaningful CMYK-flavored set
(cyan / magenta / yellow) that evokes print ink and appears only on
colorized surfaces. `--marker` remains reserved exclusively for the
"colorizing now" state.

| Token | Light ("Bone") | Dark (default) | Usage |
|---|---|---|---|
| `--bone` | `#ECE7D8` | `#0C0C0D` | Page canvas. |
| `--paper` | `#FBF9F2` | `#171718` | Elevated card / panel fill. |
| `--ink` | `#131211` | `#F3EFE4` | Borders, type, hard shadows. |
| `--ink-soft` | `#4B463F` | `#C9C4B8` | Body text. |
| `--ink-mute` | `#7D766A` | `#8B857A` | Captions, metadata. |
| `--volt` | `#5B2EFF` | `#8A6BFF` | Primary accent — CTA, links, focus, active tab. |
| `--volt-ink` | `#FFFFFF` | `#0C0C0D` | Text/icons on `--volt`. |
| `--cyan` | `#0FB6C4` | `#37D6E4` | Colorized art, "Ready" pill. |
| `--magenta` | `#FF3B6B` | `#FF5C86` | Colorized art accents. |
| `--yellow` | `#FFC400` | `#FFD23F` | Colorized art highlights, onomatopoeia. |
| `--marker` | `#FF4A1C` | `#FF6A3D` | **Reserved:** "colorizing now" seam, badge, live pill. |

### 2.2 Accent Philosophy

- **One UI accent, used with discipline.** `--volt` (electric violet) is the
  only accent that touches chrome — CTAs, links, focus rings, the active tab,
  progress fills. No second UI hue, no gradient text, no glow shadows.
- **Color is a product signal, not a theme.** `--cyan` / `--magenta` /
  `--yellow` appear **only inside colorized artwork** (covers on hover,
  library thumbnails, the reader page, the hero demo). They never style
  buttons, text, or borders. That's what makes a colorized panel read as
  "finished."
- **`--marker` is sacred.** It marks the live colorization seam/badge and the
  "Colorizing" status pill — product meaning only. It must never appear
  elsewhere, so the live-progress signal stays unmistakable.

### 2.3 Color Usage Rules

1. **Canvas is `--bone`, never pure `#000`/`#FFF`.** Cards use `--paper` for
   a subtle elevation step against the canvas.
2. **Borders are `--ink` at `2.5px`** (`--bd`) — thick and unapologetic, the
   core brutalist device. Never hairline.
3. **Shadows are hard offset, tinted to `--ink`, zero blur** (see §4.4). They
   flip with the theme.
4. **Focus rings** use `--volt` at `3px` solid with `3px` offset.
5. **Text contrast** meets WCAG AA (4.5:1 body, 3:1 large). Color is never the
   only signal — status pills always pair a dot + a word.
6. **Dark mode is default.**

### 2.4 CSS Custom Properties (source of truth)

```css
/* globals.css */
:root {                    /* Light ("Bone") */
  --bone:#ECE7D8; --paper:#FBF9F2;
  --ink:#131211; --ink-soft:#4B463F; --ink-mute:#7D766A;
  --volt:#5B2EFF; --volt-ink:#FFFFFF;
  --cyan:#0FB6C4; --magenta:#FF3B6B; --yellow:#FFC400; --marker:#FF4A1C;

  --bd:2.5px;
  --shadow-sm:4px 4px 0 var(--ink);
  --shadow:6px 6px 0 var(--ink);
  --shadow-lg:10px 10px 0 var(--ink);

  --ease:cubic-bezier(0.16,1,0.3,1);   /* entrances (decel) */
  --accel:cubic-bezier(0.7,0,0.84,0);  /* exits (accel) */
}
.dark {                    /* Dark (default) */
  --bone:#0C0C0D; --paper:#171718;
  --ink:#F3EFE4; --ink-soft:#C9C4B8; --ink-mute:#8B857A;
  --volt:#8A6BFF; --volt-ink:#0C0C0D;
  --cyan:#37D6E4; --magenta:#FF5C86; --yellow:#FFD23F; --marker:#FF6A3D;
}
```

### 2.5 Tailwind Config Snippet

```ts
// tailwind.config.ts
import type { Config } from 'tailwindcss'

const config: Config = {
  content: ['./src/**/*.{ts,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        bone: 'var(--bone)',
        paper: 'var(--paper)',
        ink: {
          DEFAULT: 'var(--ink)',
          soft: 'var(--ink-soft)',
          mute: 'var(--ink-mute)',
        },
        volt: { DEFAULT: 'var(--volt)', ink: 'var(--volt-ink)' },
        cyan: 'var(--cyan)',
        magenta: 'var(--magenta)',
        yellow: 'var(--yellow)',
        marker: 'var(--marker)',
      },
      borderWidth: { brut: '2.5px' },
      boxShadow: {
        // Hard offset, zero blur, tinted to --ink so it flips with theme.
        'brut-sm': '4px 4px 0 var(--ink)',
        'brut':    '6px 6px 0 var(--ink)',
        'brut-lg': '10px 10px 0 var(--ink)',
      },
      borderRadius: { none: '0px' }, // brutalism: sharp corners everywhere
    },
  },
  plugins: [],
}
export default config
```

---

## 3. Typography

### 3.1 Font Stack

| Role | Font | Weights | Fallback | Source |
|---|---|---|---|---|
| **Display** | **Archivo** | 400–900 | `system-ui, sans-serif` | Google Fonts |
| **Utility / UI / labels** | **Space Mono** | 400, 700 | `ui-monospace, monospace` | Google Fonts |
| **Body** | **Inter** | 400, 500, 600 | `system-ui, sans-serif` | Google Fonts |

> v2's Sora/Inter/JetBrains-Mono stack is retired. Brutalism needs a heavier,
> more industrial display face (Archivo goes to 900 and reads as a slab of
> ink), and a **monospace as the primary UI voice** — every label, button,
> stat, pill, and eyebrow is Space Mono, uppercase, tracked. That monospace
> chrome is the typographic signature.

### 3.2 Why These Fonts

- **Archivo (display)** — condensed-feeling grotesque, confident at 900,
  built for oversized uppercase headlines that behave like structural blocks.
- **Space Mono (UI/labels)** — the "raw / technical / real-time" voice. Used
  for all chrome: nav tabs, buttons, eyebrows, stats, pills, the ticker.
- **Inter (body)** — neutral, hyper-readable; carries running prose only.

### 3.3 Type Scale

Display sizes are **fluid** (`clamp`) so headlines stay huge on desktop and
never overflow on mobile. Utility and body sizes are fixed.

| Token | Size | Line-Height | Weight | Tracking | Usage |
|---|---|---|---|---|---|
| `display-hero` | `clamp(3.1rem, 9vw, 6.6rem)` | 0.9 | 900 | −0.035em | Landing hero, uppercase. |
| `display-xl` | `clamp(2.6rem, 7vw, 5rem)` | 0.85 | 900 | −0.03em | Footer statement. |
| `display-lg` | `clamp(1.9rem, 5vw, 3.2rem)` | 0.95 | 900 | −0.03em | Section / page titles. |
| `display-md` | `clamp(2rem, 6vw, 4.4rem)` | 0.92 | 900 | −0.03em | Big statement band. |
| `card-title` | `1.0–1.5rem` | 1.0 | 800 | −0.01em | Card / cover titles (Archivo). |
| `body-lg` | `clamp(1rem, 1.5vw, 1.18rem)` | 1.55 | 400 | — | Hero sub, intros (Inter). |
| `body` | `1rem` | 1.6 | 400 | — | Default body (Inter). |
| `label` | `0.66–0.8rem` | 1.4 | 700 | +0.05–0.18em | All UI chrome, UPPERCASE (Space Mono). |
| `caption` | `0.68–0.72rem` | 1.5 | 400/700 | +0.04em | Metadata, legal (Space Mono). |

### 3.4 Typography Rules

- **Display headings are UPPERCASE**, Archivo 900, tight negative tracking,
  sub-1.0 line-height so they stack as dense blocks.
- **All UI chrome is Space Mono, UPPERCASE, tracked** (`+0.05em` to `+0.18em`).
  Labels, buttons, tabs, pills, eyebrows, stats, ticker.
- **Body copy is Inter**, max-width ~`56–72ch`.
- **Eyebrows** use the `§` glyph or a pulsing `--marker` dot to signal a
  section / live state.
- **Outlined type** (`-webkit-text-stroke`) is a deliberate accent for one
  hero line and the step numbers — used sparingly.
- **No font-weight below 400.**

### 3.5 Tailwind Config (Typography)

```ts
// tailwind.config.ts
fontFamily: {
  display: ['Archivo', 'system-ui', 'sans-serif'],
  mono:    ['"Space Mono"', 'ui-monospace', 'monospace'],
  body:    ['Inter', 'system-ui', 'sans-serif'],
},
fontSize: {
  'display-hero': ['clamp(3.1rem,9vw,6.6rem)', { lineHeight: '0.9',  letterSpacing: '-0.035em' }],
  'display-lg':   ['clamp(1.9rem,5vw,3.2rem)', { lineHeight: '0.95', letterSpacing: '-0.03em'  }],
  'card-title':   ['1.15rem', { lineHeight: '1.05', letterSpacing: '-0.01em' }],
  'body-lg':      ['clamp(1rem,1.5vw,1.18rem)', { lineHeight: '1.55' }],
  'label':        ['0.74rem', { lineHeight: '1.4', letterSpacing: '0.08em' }],
  'caption':      ['0.7rem',  { lineHeight: '1.5', letterSpacing: '0.04em' }],
},
```

---

## 4. Spacing & Layout

### 4.1 Spacing Scale

Fluid section rhythm; Tailwind's 4px base for everything else.

| Token | Value | Use |
|---|---|---|
| `space-section` | `clamp(46px, 7vw, 86px)` | Between major page sections. |
| `space-block` | `clamp(26px, 4vw, 44px)` | Section-head → content. |
| `space-stack` | `1.5rem (24px)` | Between stacked elements. |
| `space-inline` | `0.75rem (12px)` | Between inline elements. |
| `space-tight` | `0.375rem (6px)` | Tags, badges, pills. |

### 4.2 Layout Grid

- **Container max-width:** `1320px` (catalog) / `760px` (reader).
- **Page padding:** `px-4 sm:px-6 lg:px-10` → `clamp(16px, 4vw, 40px)`.
- **Catalog grid:** `repeat(auto-fill, minmax(210px, 1fr))` — density adapts
  to viewport instead of hard column counts.
- **Library grid:** `repeat(auto-fill, minmax(320px, 1fr))`.
- **Exposed structural grid:** a faint 56px background grid is masked behind
  the page (radial fade), reinforcing the "engineering blueprint" register.
  Purely decorative, `pointer-events: none`, respects theme.

### 4.3 Radii

**Brutalism = sharp corners.** `border-radius: 0` everywhere. The only
rounded shapes are true circles: status dots and the pulsing live indicator
(`border-radius: 50%`).

### 4.4 Borders & Shadows

Borders and shadows *are* the design language.

- **Borders:** `2.5px` solid `--ink` (`--bd`) on every card, button, input,
  chip, pill, and panel.
- **Shadows:** hard offset, **zero blur**, tinted to `--ink` (flips with
  theme). No soft ambient shadows anywhere.

| Token | Value | Use |
|---|---|---|
| `shadow-brut-sm` | `4px 4px 0 var(--ink)` | Chips, small buttons, icon buttons, toggles. |
| `shadow-brut` | `6px 6px 0 var(--ink)` | Cards, buttons, search bar, stat bar. |
| `shadow-brut-lg` | `10px 10px 0 var(--ink)` | Hero demo, steps block, reader page, auth card. |

The **press mechanic** is core: on hover a control lifts *out* of its shadow
(`translate(-3px,-3px)` → `9px 9px`); on `:active` it slams *into* it
(`translate(3px,3px)` → `1px 1px`). Every interactive surface does this.

---

## 5. Motion

### 5.1 Principles

- **Physical, not floaty.** Motion communicates state and rewards touch.
- **Easing:** `cubic-bezier(0.16,1,0.3,1)` (`--ease`, decel) for entrances;
  `cubic-bezier(0.7,0,0.84,0)` (`--accel`) for exits. Same curves as v2 —
  continuity of feel.
- **Duration scale:** `fast 150ms` (hover, press) · `base 250ms` (component
  enter/exit) · `slow 400–450ms` (view transitions, colorization). No
  animation over ~500ms except the ambient hero demo and marquee.
- **Tech:** built to run on **GSAP** (hero clip-reveal, scroll reveals via
  `ScrollTrigger`, the colorization timeline) + **Framer Motion** in the real
  app for component-level enter/exit and the auth tab slider. CSS handles the
  press mechanic, the marquee, and all hover states.

### 5.2 The Colorization Moment — *the signature*

The most important motion in the product, and the hero of the landing page.

```
      B&W (grayscale layer)     │     COLOR (base layer)
   ───────────────────────────►│◄───────────────────────────
        clipped away            │        revealed
                                █  ← --marker seam + draggable grip
                             (live line, glowing)
```

- Two identical layers stack: a **color** base and a **grayscale** copy on
  top, clipped by a vertical seam (`clip-path: inset(0 0 0 var(--seam))`).
- A `2–3px` **`--marker` line** marks the seam, with a draggable grip. Users
  can scrub B&W ⇄ color by hand; a live `NN% COLOR` readout updates.
- On the **landing hero** the seam auto-sweeps B&W → color over ~1.9s, holds
  on full color, eases back, and loops — an ambient, hypnotic "before/after."
- In the **reader**, the grayscale layer cross-fades to `0` over ~450ms
  (250ms swap + overlap), with the "Colorizing" badge fading out. Perceived
  duration ~350ms — feels instant.

### 5.3 Ambient & Chrome Motion

- **Marquee ticker** (nav): infinite horizontal scroll (~26s), pauses on
  hover. Runs the product's live states in Space Mono on a `--volt` bar.
- **Hero headline:** clip-reveal — lines slide up from `110%` inside
  overflow-hidden masks, staggered.
- **Staggered reveals:** on view-enter and on scroll (`ScrollTrigger`,
  `toggleActions: play none none none`), elements rise + fade in with a small
  stagger. Each view is owned by exactly one reveal path (no double-binding).
- **Magnetic buttons:** primary/ink CTAs pull toward the cursor on
  `pointer:fine` devices, then snap back on leave.
- **View transitions:** switching route fades + lifts the incoming view.

### 5.4 Reduced Motion

`prefers-reduced-motion: reduce` makes every effect a **no-op**:

```css
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration:.001ms !important;
    animation-iteration-count:1 !important;
    transition-duration:.001ms !important;
  }
  .ticker .track { animation:none; transform:none; }
}
```

The marquee freezes, the demo shows fully colored, the reader does an instant
swap, and reveals show content immediately.

### 5.5 Graceful Degradation (non-negotiable)

Every motion enhancement has a static fallback. If **GSAP fails to load** or
WebGL/JS is unavailable, all content renders visible and usable — nothing
stays hidden waiting on an animation. The press mechanic, marquee, and hover
states are pure CSS and always work. This is a hard requirement, not a
nice-to-have.

---

## 6. Iconography

- **Library:** `lucide-react` (MIT, tree-shakable). Inline SVG in the
  prototype.
- **Stroke width:** `2–2.5` — heavier than v2's 1.5 to match the thick-border
  aesthetic.
- **Default sizes:** 18px (inline), 20–24px (UI chrome), 16px (compact).
- **No emoji in chrome**, with one intentional exception: the `⚡` "ready /
  live" glyph, which reads as a product mark, not decoration.

---

## 7. Component Library (Frontend)

The frontend ships its own minimal, typed component set — no Material-UI,
Chakra, or wholesale shadcn. Every component carries the same DNA: `2.5px`
ink border, hard offset shadow, sharp corners, mono labels, press mechanic.

### 7.1 Core Primitives

| Component | Purpose | Variants / Key Props |
|---|---|---|
| `<Button>` | Primary action | `variant: 'primary' \| 'ink' \| 'ghost'`, `size: 'sm' \| 'md'`, `block`, `loading`. Press mechanic + magnetic (primary). |
| `<IconButton>` | Icon-only | `icon`, `aria-label`. Square, bordered, press mechanic. |
| `<Card>` | Container | Border + `shadow-brut`; hover lifts. |
| `<Input>` | Text input | `label` (mono uppercase), inset field on `--bone`, focus casts `shadow-brut-sm`. |
| `<Badge>` / `<Pill>` | Status/tag | `tone: 'ready'(cyan) \| 'live'(marker) \| 'bw'(mute) \| 'accent'`; dot + word. |
| `<Toggle>` | Binary switch | Colorized ⇄ Simple; segmented, `--ink` fill on active. |
| `<Chip>` | Filter | Bordered, `--volt` fill when `on`; press mechanic. |
| `<Ticker>` | Live marquee | Infinite scroll of product states; `aria-hidden`. |
| `<Skeleton>` | Loader block | Surface rect + subtle shimmer. |
| `<Modal>` / `<Toast>` / `<Tooltip>` | Overlays | Bordered, `shadow-brut-lg`, sharp corners. |

### 7.2 Reader-Specific

| Component | Purpose |
|---|---|
| `<PageView>` | Color base + grayscale overlay; cross-fade swap (§5.2). |
| `<ReaderChrome>` | Sticky top bar: back button, chapter selector, `<ReadingModeToggle>`. |
| `<ProgressBar>` | Split `rbar` fills flanking the page counter; `--volt`. |
| `<LookaheadIndicator>` | Dashed-border "Next chapter ready ⚡" pill. |
| `<SkeletonPage>` | Grayscale placeholder + "Colorizing" badge. |

### 7.3 Browse-Specific

| Component | Purpose |
|---|---|
| `<MangaCard>` | B&W titled cover that flips to **colorized art on hover**; title + chapter count + status pill. |
| `<SearchBar>` | Bordered, mono input with leading icon divider; debounced. |
| `<FilterChips>` | All / Action / Ready / Colorizing / New. |

### 7.4 Auth-Specific

| Component | Purpose |
|---|---|
| `<AuthForm>` | Sign in / Sign up tabs with a sliding `--volt` indicator (`layoutId` in Framer Motion); email/password (+ name on sign-up); error state. |
| `<AuthGateNotice>` | Inline "sign in to read" prompt when an unauthenticated visitor taps a cover from Browse. |

### 7.5 Library-Specific

| Component | Purpose |
|---|---|
| `<LibraryCard>` | Colorized thumbnail + title + "Ch. N · p. M" + `--volt` progress bar + status pill + `<ReadingModeToggle>`. |
| `<ReadingModeToggle>` | Colorized ⇄ Simple (B&W); on `<LibraryCard>` and reader chrome — both write `reading_status.colorization_mode`. |

### 7.6 Shared Chrome

| Component | Purpose |
|---|---|
| `<Nav>` | Sticky, bordered. Brand mark (violet block) + mono tabs (active = ink fill) + theme toggle + Sign-in CTA. Collapses to a full-screen brutalist sheet under 720px. |
| `<ThemeToggle>` | Dark (default) ⇄ Light ("Bone"). |

---

## 8. Layouts

Route map: `/` (landing, public) → `/auth` (public) → `/browse`, `/library`,
`/profile`, `/read/[id]/[chapter]` (all require a signed-in session, share one
protected-route layout; unauthenticated visitors are redirected to `/auth`).

Every page sits under the persistent **Nav + Ticker** chrome.

### 8.1 Landing Page (`/`)

```
┌──────────────────────────────────────────────────────┐
│ NAV  ▐C▌ CLAPY      Browse Library Reader Profile ◐ [Sign in]│
├──────────────────────────────────────────────────────┤
│ ◄◄ TICKER: REAL-TIME COLORIZATION · 4,201 PANELS · ⚡ ►►│
├──────────────────────────────────────────────────────┤
│  ● AI MANGA COLORIZER · LIVE                          │
│  INK GOES IN.                    ┌──────────────────┐ │
│  COLOR COMES         (violet)    │  ▓▓▓▓│░░░░  DEMO  │ │
│  OUT.                (outline)   │  gray│color seam │ │
│  ─ sub copy ─                    │  ⇆ draggable grip│ │
│  [ GET STARTED → ] [ Browse ]    └──────────────────┘ │
│  ┌────────┬────────┬────────┐                         │
│  │~350ms  │ 1.2M   │  24     │  stat bar (bordered)   │
│  └────────┴────────┴────────┘                         │
├──────────────────────────────────────────────────────┤
│  § FEATURED — "Made to be seen in color"  [See all →] │
│  ▐card▌▐card▌▐card▌▐card▌▐card▌  (hover → color)       │
├──────────────────────────────────────────────────────┤
│  ▓ STATEMENT BAND (ink fill): "B&W is a waiting room. │
│    We ship the exit." (violet)                        │
├──────────────────────────────────────────────────────┤
│  § HOW IT WORKS  01 Open · 02 Colorize · 03 Read      │
├──────────────────────────────────────────────────────┤
│  FOOTER: "COLOR ARRIVES IN A BLINK." + link columns   │
└──────────────────────────────────────────────────────┘
```

### 8.2 Sign-in / Sign-up (`/auth`)

```
┌───────────────────────────────────┐
│      ● /AUTH                        │
│      WELCOME BACK.                  │
│      sign-in dispatches your reads  │
│   ┌─────────────────────────────┐  │
│   │ [ SIGN IN ][ SIGN UP ] ◄slider│  │
│   │ Email  [ ................. ] │  │
│   │ Passwd [ ................. ] │  │
│   │ [ SIGN IN → ]  (block)      │  │
│   └─────────────────────────────┘  │
│   On success → /library (F-5.11)   │
└───────────────────────────────────┘
```

### 8.3 Browse (`/browse`)

```
┌──────────────────────────────────────────┐
│ § BROWSE   THE CATALOG.                    │
│ [🔍 Search series, author, genre… ]        │
│ [All][Action][Ready ⚡][Colorizing][New]   │
│ ┌────┐┌────┐┌────┐┌────┐┌────┐  auto-fill │
│ │Card││Card││Card││Card││Card│  minmax210 │
│ └────┘└────┘└────┘└────┘└────┘             │
│  (empty state: "No hits." + reset hint)    │
└──────────────────────────────────────────┘
```

### 8.4 Library (`/library`)

```
┌──────────────────────────────────────────┐
│ § LIBRARY   CONTINUE READING.              │
│ auto-populated from reading_status         │
│ ┌───────────────────┐┌───────────────────┐│
│ │▐img▌ VOLT RONIN    ││▐img▌ RED MERIDIAN  ││
│ │ Ch.5 · p.12        ││ Ch.2 · p.4         ││
│ │ ▓▓▓▓▓▓▓░░ 66%       ││ ▓▓░░░░░░ 22%        ││
│ │ Ready ⚡  [Col⇄Sim] ││ Colorizing [Col⇄Sim]││
│ └───────────────────┘└───────────────────┘│
└──────────────────────────────────────────┘
```

### 8.5 Profile (`/profile`)

```
┌──────────────────────────────────────────┐
│ § PROFILE   YOUR ACCOUNT.                  │
│ ▐ Signed in as  reader@clapy.io  [Sign out]│
│ ▐ Default reading mode      [Col ⇄ Simple] │
│ ▐ Theme  Dark (night)          [ Switch ]  │
│ ▐ Panels colorized  8,340   [Engine healthy]│
└──────────────────────────────────────────┘
```

### 8.6 Reader (`/read/[id]/[chapter]`)

```
┌──────────────────────────────────────────┐
│ [← Voltronin]  CHAPTER 05 / 24  [Col⇄Sim] │  sticky chrome
├──────────────────────────────────────────┤
│ ┌──────────────────────────────────────┐ │
│ │ ● Colorizing                          │ │
│ │      PageView: grayscale overlay      │ │
│ │      cross-fades to color (~450ms)    │ │
│ └──────────────────────────────────────┘ │
│ [← Prev]  ▓▓▓▓ 03 / 18 ▓▓▓▓  [ Next → ]  │
│ - - Next chapter is colorized & ready ⚡- -│
└──────────────────────────────────────────┘
```

The reader is the most fluid layout — single column, max-width `760px`,
centered, so the page breathes.

---

## 9. Accessibility

- **WCAG 2.1 AA** is the floor.
- All images/panels have `alt`; the reader offers a text-only chapter mode.
- All interactive elements reachable by keyboard; **focus rings always visible**
  (`3px` `--volt`, `3px` offset).
- **Color is never the only signal** — status pills pair a colored dot with a
  word; the heavy borders and press mechanic carry state non-chromatically.
- `prefers-reduced-motion` fully respected (§5.4).
- The marquee ticker is `aria-hidden`; live colorization updates use
  `aria-live="polite"`.
- Contrast holds in both themes; `--ink`/`--bone` pairs are AA+.

---

## 10. Responsive Breakpoints

Standard Tailwind scale, plus the specific reflow points the layout actually
uses:

| Width | Behavior |
|---|---|
| `≤ 900px` | Hero stacks to one column (demo centers, max 460px); the 3-up "How it works" steps stack vertically with bottom borders. |
| `≤ 720px` | Nav tabs collapse into a hamburger → full-screen brutalist sheet; hero stat bar wraps 2×2. Display type scales down via `clamp`. |
| `≤ 440px` | Library cards stack (thumbnail on top, 16:9); brand wordmark hides, leaving the mark. |

| Token | Min | Use |
|---|---|---|
| `sm` | 640px | Large phone. |
| `md` | 768px | Tablet portrait. |
| `lg` | 1024px | Small laptop. |
| `xl` | 1280px | Desktop. |
| `2xl` | 1536px | Wide desktop. |

Typography and section rhythm are **fluid** (`clamp`) between these, so the
layout scales continuously rather than snapping.

---

## 11. What We Will NOT Build (UI)

| Idea | Why Not |
|---|---|
| Custom 3D page-flip animation | Distracts from reading; performance hit. |
| Second UI accent hue / gradient text | Breaks the one-accent discipline; reads as "AI slop." |
| Color on non-colorized surfaces | Dilutes the product signal — color must *mean* "finished." |
| Soft/ambient blurred shadows | Off-language; brutalism uses hard offset shadows only. |
| Background music player | Scope creep. |
| Comic-panel-zoom modal | Nice-to-have; not v1. |
| Community comments | Out of scope; we are a renderer. |

---

## 12. Design Tokens at a Glance

```yaml
# Single source of truth (mirrored in tailwind.config.ts + globals.css)
concept: "Ink goes in, color comes out — monochrome brutalism that
          detonates into color only where the product's magic fires."

brand:
  bone:   "#ECE7D8"   # dark (default): #0C0C0D   — page canvas
  paper:  "#FBF9F2"   # dark (default): #171718   — card fill
  ink:    "#131211"   # dark (default): #F3EFE4   — borders/type/shadow
  volt:   "#5B2EFF"   # dark (default): #8A6BFF   — the ONLY UI accent
  # product-magic color (colorized surfaces only):
  cyan:   "#0FB6C4"
  magenta:"#FF3B6B"
  yellow: "#FFC400"
  marker: "#FF4A1C"   # RESERVED: "colorizing now" seam/badge/pill

structure:
  border: "2.5px solid ink"
  radius: "0"                       # sharp corners everywhere
  shadow: "6px 6px 0 ink"           # hard offset, zero blur, theme-flipping
  press:  "hover lifts out of shadow; active slams into it"

type:
  display: Archivo          # 400–900, UPPERCASE headlines
  ui:      "Space Mono"     # all chrome/labels, UPPERCASE, tracked
  body:    Inter

motion:
  fast: 150ms   # hover / press
  base: 250ms   # component enter/exit
  slow: 450ms   # view transition / colorization
  ease:  cubic-bezier(0.16, 1, 0.3, 1)   # entrances
  accel: cubic-bezier(0.7, 0, 0.84, 0)   # exits
  signature: "draggable B&W⇄color seam (hero auto-sweeps + loops)"
  stack: [GSAP + ScrollTrigger, Framer Motion, CSS press/marquee]
  fallback: "every effect no-ops under reduced-motion or if GSAP fails"
```

---

*Design is iterative. v3 replaced the restrained premium-SaaS register (v2)
with a neo-brutalist system per explicit product direction. The governing
rule survives every future change: color is a product signal, never
decoration — spend it only where colorization actually happens.*
