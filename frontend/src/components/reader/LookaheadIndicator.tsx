/** Dashed-border "next chapter ready" pill — design.md v4 §7.2. Reflects the real lookahead engine (F-1.4). */
export function LookaheadIndicator() {
  return (
    <div className="mt-5 flex items-center gap-2.5 border-brut border-dashed border-ink px-4 py-3 font-mono text-[0.76rem] uppercase tracking-[0.05em] text-ink-soft">
      <span className="text-cyan" aria-hidden>
        ⚡
      </span>
      Next chapter is already colorized &amp; ready.
    </div>
  );
}
