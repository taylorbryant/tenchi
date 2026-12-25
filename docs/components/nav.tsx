"use client";
import { ChevronRightIcon } from "@heroicons/react/16/solid";
import { Bars3Icon, XMarkIcon } from "@heroicons/react/24/outline";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef } from "react";
import { LogoMark } from "@/components/logo-mark";
import { SearchButton } from "@/components/search";
import { ThemeToggle } from "@/components/theme-toggle";
import { type DocsRoute, docsSections, getSectionLabel } from "@/lib/docs";

function NavLinks({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname().replace(/\/$/, "") || "/";
  const current = getSectionLabel(pathname);
  function links(routes: readonly DocsRoute[]) {
    return routes.map((route) => (
      <Link
        className="nav-row"
        key={route.path}
        href={route.path}
        aria-current={pathname === route.path ? "page" : undefined}
        onClick={onNavigate}
      >
        {route.navLabel}
      </Link>
    ));
  }
  const first = docsSections[0];
  const last = docsSections[docsSections.length - 1];
  return (
    <nav aria-label="Documentation" className="grid gap-7 text-base sm:text-sm">
      <div>
        <p className="nav-label">{first.label}</p>
        {links(first.routes)}
      </div>
      <div>
        <p className="nav-label">Guides</p>
        {docsSections.slice(1, -1).map(({ label, routes }) => (
          <details key={label} open={label === current} className="group">
            <summary className="nav-row justify-between">
              <span>{label}</span>
              <ChevronRightIcon className="size-4 shrink-0 fill-ink-muted group-open:rotate-90" />
            </summary>
            <div className="my-1 ml-3 border-l border-border pl-2">
              {links(routes)}
            </div>
          </details>
        ))}
      </div>
      <div>
        <p className="nav-label">{last.label}</p>
        {links(last.routes)}
      </div>
    </nav>
  );
}
const github = "https://github.com/taylorbryant/tenchi";
export function Header() {
  const menu = useRef<HTMLDialogElement>(null);
  const pathname = usePathname();
  useEffect(() => {
    const desktop = window.matchMedia("(min-width: 64rem)");
    function close() {
      if (desktop.matches) menu.current?.close();
    }
    desktop.addEventListener("change", close);
    return () => desktop.removeEventListener("change", close);
  }, []);
  return (
    <header className="sticky top-0 z-40 border-b border-border bg-bg">
      <div className="frame flex h-16 items-center justify-between gap-3 sm:h-18">
        <Link
          href="/"
          aria-label="Tenchi home"
          className="flex items-center gap-2.5 text-xl font-semibold tracking-tight"
        >
          <LogoMark className="size-7 shrink-0" />
          Tenchi
        </Link>
        <div className="flex items-center gap-3 text-sm text-ink-light sm:gap-5">
          <SearchButton />
          <a className="font-medium hover:text-ink max-sm:hidden" href={github}>
            GitHub
          </a>
          <ThemeToggle />
          <button
            type="button"
            aria-label="Open menu"
            aria-haspopup="dialog"
            className="icon-button lg:hidden"
            onClick={() => menu.current?.showModal()}
          >
            <Bars3Icon className="size-6" />
          </button>
        </div>
      </div>
      <dialog
        ref={menu}
        className="m-0 h-dvh max-h-none w-full max-w-none overscroll-contain bg-bg text-ink"
        aria-label="Menu"
      >
        <div className="frame">
          <div className="sticky top-0 flex h-16 items-center justify-between bg-bg">
            <p className="font-semibold">Documentation</p>
            <button
              type="button"
              aria-label="Close menu"
              className="icon-button"
              onClick={() => menu.current?.close()}
            >
              <XMarkIcon className="size-6" />
            </button>
          </div>
          <div className="py-4">
            <NavLinks key={pathname} onNavigate={() => menu.current?.close()} />
          </div>
          <a href={github} className="nav-row mb-8">
            GitHub
          </a>
        </div>
      </dialog>
    </header>
  );
}
export function Sidebar() {
  const pathname = usePathname();
  const ref = useRef<HTMLElement>(null);
  // biome-ignore lint/correctness/useExhaustiveDependencies: bring the active link into view on navigation
  useEffect(() => {
    const aside = ref.current;
    const link = aside?.querySelector('[aria-current="page"]');
    if (!aside || !link) return;
    const bounds = aside.getBoundingClientRect();
    const target = link.getBoundingClientRect();
    if (target.top < bounds.top || target.bottom > bounds.bottom)
      aside.scrollTop += target.top - bounds.top - 64;
  }, [pathname]);
  return (
    <aside
      ref={ref}
      className="sticky top-28 max-h-[calc(100dvh-8rem)] self-start overflow-y-auto overscroll-contain p-1 pb-7 max-lg:hidden"
    >
      <NavLinks key={pathname} />
    </aside>
  );
}
