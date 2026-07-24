import Link from 'next/link';
import type { MDXComponents } from 'mdx/types';

/**
 * Required by `@next/mdx` (App Router convention — Next.js looks for this
 * exact file at the project's `src/` root) to style every `.mdx` page
 * under `app/docs/**` with the same brutalist tokens the rest of the app
 * uses (design.md v4), instead of unstyled browser defaults.
 */
export function useMDXComponents(components: MDXComponents): MDXComponents {
  return {
    h1: (props) => (
      <h1
        className="mb-5 font-display text-display-md font-black uppercase leading-[0.95]"
        {...props}
      />
    ),
    h2: (props) => (
      <h2
        className="mb-3.5 mt-[clamp(28px,4vw,44px)] font-display text-[1.6rem] font-extrabold uppercase tracking-[-0.01em] first:mt-0"
        {...props}
      />
    ),
    h3: (props) => (
      <h3 className="mb-2.5 mt-7 font-display text-[1.15rem] font-extrabold uppercase" {...props} />
    ),
    p: (props) => <p className="mb-4 max-w-[70ch] leading-[1.65] text-ink-soft" {...props} />,
    ul: (props) => (
      <ul className="mb-4 ml-5 list-disc space-y-1.5 text-ink-soft marker:text-volt" {...props} />
    ),
    ol: (props) => (
      <ol className="mb-4 ml-5 list-decimal space-y-1.5 text-ink-soft marker:text-volt" {...props} />
    ),
    li: (props) => <li className="leading-[1.6]" {...props} />,
    a: ({ href, ...props }) => {
      if (href?.startsWith('/')) {
        return (
          <Link
            href={href as never}
            className="font-semibold text-ink underline decoration-2 underline-offset-2 hover:text-volt"
            {...props}
          />
        );
      }
      return (
        <a
          href={href}
          target="_blank"
          rel="noopener noreferrer"
          className="font-semibold text-ink underline decoration-2 underline-offset-2 hover:text-volt"
          {...props}
        />
      );
    },
    code: (props) => (
      <code
        className="rounded-none border-brut border-ink bg-bone px-1.5 py-0.5 font-mono text-[0.85em]"
        {...props}
      />
    ),
    pre: (props) => (
      <pre
        className="mb-4 overflow-x-auto border-brut border-ink bg-ink p-4 font-mono text-[0.85rem] leading-[1.6] text-bone [&_code]:border-0 [&_code]:bg-transparent [&_code]:p-0"
        {...props}
      />
    ),
    blockquote: (props) => (
      <blockquote
        className="my-4 border-l-brut border-volt py-1 pl-4 text-ink-soft italic"
        {...props}
      />
    ),
    hr: (props) => <hr className="my-8 border-t-brut border-ink" {...props} />,
    strong: (props) => <strong className="font-bold text-ink" {...props} />,
    table: (props) => (
      <div className="mb-4 overflow-x-auto border-brut border-ink">
        <table className="w-full border-collapse text-left text-[0.9rem]" {...props} />
      </div>
    ),
    th: (props) => (
      <th
        className="border-b-brut border-ink bg-bone px-3 py-2 font-mono text-[0.72rem] font-bold uppercase tracking-[0.08em]"
        {...props}
      />
    ),
    td: (props) => <td className="border-b border-ink/15 px-3 py-2 text-ink-soft" {...props} />,
    ...components,
  };
}
