const MESSAGES = [
  'Real-time colorization',
  '4,201 panels today',
  'Zero wait',
  'B&W in · color out',
  'Ready in a blink',
];

/**
 * Live marquee — design.md v4 §7.6/§5.3. Persistent below `<Header>` on
 * every route. Pure CSS animation (Tailwind's `animate-ticker`), pauses on
 * hover, freezes under reduced motion (globals.css `.ticker-track` override).
 * The content list is duplicated so the `-50%` translate loops seamlessly.
 */
export function Ticker() {
  const items = [...MESSAGES, ...MESSAGES];
  return (
    <div
      aria-hidden
      className="overflow-hidden whitespace-nowrap border-b-brut border-ink bg-volt text-volt-ink [&:hover_.ticker-track]:[animation-play-state:paused]"
    >
      <div className="ticker-track inline-flex animate-ticker gap-0 py-2 will-change-transform">
        {items.map((msg, i) => (
          <span
            key={i}
            className="inline-flex items-center gap-[26px] px-[26px] font-mono text-[0.8rem] font-bold uppercase tracking-[0.1em]"
          >
            {msg}
            <span aria-hidden>⚡</span>
          </span>
        ))}
      </div>
    </div>
  );
}
