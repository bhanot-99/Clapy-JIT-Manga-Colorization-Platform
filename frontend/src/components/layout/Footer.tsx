/** design.md §8.1 footer — kept minimal until Phase 9's fuller marketing footer. */
export function Footer() {
  return (
    <footer className="border-t border-ink-300/60 py-10">
      <div className="mx-auto max-w-[1280px] px-4 text-body-sm text-ink-500 sm:px-6 lg:px-8">
        <p>© {new Date().getFullYear()} Neural Palette. Be a calculator, not a hard drive.</p>
      </div>
    </footer>
  );
}
