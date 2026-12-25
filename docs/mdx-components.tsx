import type { MDXComponents } from "mdx/types";
import Link from "next/link";
import { CopyButton } from "@/components/copy-button";

export function useMDXComponents(components: MDXComponents): MDXComponents {
  return {
    h2: ({ id, children }) => (
      <h2 id={id}>
        <a href={`#${id}`}>{children}</a>
      </h2>
    ),
    h3: ({ id, children }) => (
      <h3 id={id}>
        <a href={`#${id}`}>{children}</a>
      </h3>
    ),
    a: ({ href = "", children }) =>
      href.startsWith("/") ? (
        <Link href={href}>{children}</Link>
      ) : (
        <a href={href}>{children}</a>
      ),
    pre: ({ children, ...props }) => (
      <div data-code-block className="relative rounded-xl bg-surface">
        <pre {...props}>{children}</pre>
        <CopyButton />
      </div>
    ),
    table: ({ children }) => (
      <div data-table className="-mx-5 overflow-x-auto sm:mx-0">
        <div className="inline-block min-w-full px-5 align-middle sm:px-0">
          <table>{children}</table>
        </div>
      </div>
    ),
    ...components,
  };
}
