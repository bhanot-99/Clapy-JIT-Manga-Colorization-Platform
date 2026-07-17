export default function HomePage() {
  return (
    <main className="mx-auto flex min-h-screen max-w-5xl flex-col items-center justify-center px-6 text-center">
      <p className="mb-4 font-mono text-caption uppercase tracking-widest text-accent">
        Neural Palette
      </p>
      <h1 className="font-display text-display-xl font-bold leading-tight">
        Color arrives in a blink.
      </h1>
      <p className="mt-6 max-w-prose text-body-lg text-ink-700 dark:text-ink-300">
        A stateless AI middleware that colorizes black-and-white manga in real time.
        Be a calculator, not a hard drive.
      </p>
      <p className="mt-12 font-mono text-caption text-ink-500">
        v0.1.0 · phase 0 · foundation
      </p>
    </main>
  );
}
