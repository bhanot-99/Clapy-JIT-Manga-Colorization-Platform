/**
 * Library (`/library`) — stubbed per phases.md's Phase 7 goal: the real
 * `<LibraryCard>` grid (design.md §8.5) depends on `reading_status` wiring
 * that Phase 8 builds. This exists now only so the app-shell nav link
 * doesn't dead-end.
 */
export default function LibraryPage() {
  return (
    <div>
      <h1 className="font-display text-display-lg font-semibold">Library</h1>
      <p className="mt-4 max-w-prose text-body text-ink-700">
        Your in-progress series will appear here, auto-populated from your reading history, once
        Phase 8 wires up <code className="font-mono text-body-sm">reading_status</code>.
      </p>
    </div>
  );
}
