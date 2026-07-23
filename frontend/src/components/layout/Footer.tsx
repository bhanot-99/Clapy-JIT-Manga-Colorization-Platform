/** design.md §8.1 footer — kept minimal until Phase 9's fuller marketing footer. */
export function Footer() {
  return (
    <footer className="border-t border-gray-300 py-10 dark:border-gray-700">
      <div className="mx-auto max-w-6xl px-4 text-sm text-gray-500 sm:px-6 lg:px-8">
        <p>© {new Date().getFullYear()} Neural Palette. Be a calculator, not a hard drive.</p>
      </div>
    </footer>
  );
}
