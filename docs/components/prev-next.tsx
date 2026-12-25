import { ArrowLeftIcon, ArrowRightIcon } from "@heroicons/react/16/solid";
import Link from "next/link";
import { type DocsPath, getAdjacentDocsRoutes } from "@/lib/docs";

export function PrevNext({ path }: { path: DocsPath }) {
  const { previous, next } = getAdjacentDocsRoutes(path);
  return (
    <nav
      aria-label="Pagination"
      className="flex items-center justify-between gap-5 border-t border-border pt-5 text-base font-medium sm:text-sm"
    >
      {previous ? (
        <Link
          rel="prev"
          className="flex items-center gap-2 hover:text-accent"
          href={previous.path}
        >
          <ArrowLeftIcon className="size-4 shrink-0" />
          {previous.navLabel}
        </Link>
      ) : (
        <span />
      )}
      {next && (
        <Link
          rel="next"
          className="flex items-center gap-2 text-right hover:text-accent"
          href={next.path}
        >
          {next.navLabel}
          <ArrowRightIcon className="size-4 shrink-0" />
        </Link>
      )}
    </nav>
  );
}
