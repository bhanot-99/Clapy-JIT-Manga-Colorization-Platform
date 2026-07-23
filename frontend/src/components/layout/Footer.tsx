import Link from 'next/link';

type FooterRoute = '/browse' | '/library' | '/auth' | '/profile';

const COLUMNS: { title: string; links: { href: FooterRoute; label: string }[] }[] = [
  {
    title: 'Product',
    links: [
      { href: '/browse', label: 'Browse' },
      { href: '/library', label: 'Library' },
    ],
  },
  {
    title: 'Account',
    links: [
      { href: '/auth', label: 'Sign in' },
      { href: '/auth', label: 'Sign up' },
      { href: '/profile', label: 'Profile' },
    ],
  },
];

/** design.md v4 §8.1 footer — big statement + link columns. */
export function Footer() {
  return (
    <footer className="border-t-brut border-ink">
      <div className="mx-auto max-w-[1320px] px-4 py-11 sm:px-6 lg:px-10">
        <p className="font-display text-display-md font-black uppercase leading-[0.85] tracking-[-0.03em]">
          COLOR
          <br />
          ARRIVES IN A <span className="text-volt">BLINK.</span>
        </p>

        <div className="mt-10 flex flex-wrap items-start justify-between gap-8">
          <div className="max-w-[260px]">
            <Link href="/" className="mb-3.5 flex items-center gap-2.5">
              <div className="flex h-[34px] w-[34px] items-center justify-center border-brut border-ink bg-volt shadow-brut-sm">
                <span className="font-display text-xl font-black leading-none text-volt-ink">
                  C
                </span>
              </div>
              <span className="font-display text-[1.15rem] font-black tracking-[-0.03em]">
                CLAP<span className="text-volt">Y</span>
              </span>
            </Link>
            <p className="text-[0.85rem] text-ink-mute">
              AI middleware that colorizes manga in real time. Neural Palette engine.
            </p>
          </div>

          {COLUMNS.map((col) => (
            <div key={col.title}>
              <h5 className="mb-3 font-mono text-[0.7rem] uppercase tracking-[0.12em] text-ink-mute">
                {col.title}
              </h5>
              {col.links.map((link, i) => (
                <Link
                  key={`${link.href}-${i}`}
                  href={link.href}
                  className="block py-[3px] text-[0.92rem] text-ink-soft transition-colors hover:text-volt"
                >
                  {link.label}
                </Link>
              ))}
            </div>
          ))}

          <div>
            <h5 className="mb-3 font-mono text-[0.7rem] uppercase tracking-[0.12em] text-ink-mute">
              Company
            </h5>
            <span className="block py-[3px] text-[0.92rem] text-ink-soft">About</span>
            <span className="block py-[3px] text-[0.92rem] text-ink-soft">Engine</span>
            <span className="block py-[3px] text-[0.92rem] text-ink-soft">Status ⚡</span>
          </div>
        </div>

        <div className="mt-9 flex flex-wrap justify-between gap-2.5 border-t-brut border-ink pt-[18px]">
          <span className="font-mono text-[0.72rem] text-ink-mute">
            © {new Date().getFullYear()} CLAPY — NEURAL PALETTE
          </span>
          <span className="font-mono text-[0.72rem] text-ink-mute">BUILT FOR NIGHT READING</span>
        </div>
      </div>
    </footer>
  );
}
