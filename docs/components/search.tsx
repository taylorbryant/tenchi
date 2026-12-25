"use client";

import { MagnifyingGlassIcon as MagnifierIcon } from "@heroicons/react/16/solid";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";

import { withBasePath } from "@/lib/base-path";
import {
  type SearchEntry,
  type SearchResult,
  search,
  tokenize,
} from "@/lib/search";

let indexPromise: Promise<SearchEntry[]> | null = null;

function loadSearchIndex(): Promise<SearchEntry[]> {
  if (!indexPromise) {
    indexPromise = fetch(withBasePath("/search-index.json"))
      .then((response) => {
        if (!response.ok) {
          throw new Error(`search index request failed: ${response.status}`);
        }
        return response.json() as Promise<SearchEntry[]>;
      })
      .catch((error) => {
        indexPromise = null;
        throw error;
      });
  }
  return indexPromise;
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function Highlighted({ text, terms }: { text: string; terms: string[] }) {
  const pattern = useMemo(() => {
    if (terms.length === 0) return null;
    return new RegExp(`(${terms.map(escapeRegExp).join("|")})`, "gi");
  }, [terms]);

  if (!pattern) return <>{text}</>;

  const parts = text.split(pattern);
  return (
    <>
      {parts.map((part, index) =>
        index % 2 === 1 ? (
          <mark
            // biome-ignore lint/suspicious/noArrayIndexKey: parts are positional fragments of a single string
            key={index}
            className="bg-transparent font-semibold text-accent"
          >
            {part}
          </mark>
        ) : (
          part
        ),
      )}
    </>
  );
}

function resultHref(result: SearchResult): string {
  const { route, headingId } = result.entry;
  return headingId ? `${route}#${headingId}` : route;
}

function revealExample() {
  const target = document.getElementById(window.location.hash.slice(1));
  if (target instanceof HTMLDetailsElement && !target.open) {
    target.open = true;
    target.scrollIntoView({ block: "start" });
  }
}

function SearchDialog({ onClose }: { onClose: () => void }) {
  const router = useRouter();
  const pathname = usePathname();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const [query, setQuery] = useState("");
  const [entries, setEntries] = useState<SearchEntry[] | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);
  const terms = useMemo(() => tokenize(query), [query]);
  const results = useMemo(
    () => (entries ? search(entries, query) : []),
    [entries, query],
  );

  useEffect(() => {
    let cancelled = false;
    loadSearchIndex()
      .then((loaded) => {
        if (!cancelled) setEntries(loaded);
      })
      .catch(() => {
        if (!cancelled) setLoadError(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    const dialog = dialogRef.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);

  // Close if a navigation happens outside the palette while it is open.
  const mountPathname = useRef(pathname);
  useEffect(() => {
    if (pathname !== mountPathname.current) onClose();
  }, [pathname, onClose]);

  // biome-ignore lint/correctness/useExhaustiveDependencies: scroll the active option into view whenever selection or results change
  useEffect(() => {
    const option = listRef.current?.querySelector('[aria-selected="true"]');
    option?.scrollIntoView({ block: "nearest" });
  }, [activeIndex, results]);

  function go(result: SearchResult) {
    onClose();
    const href = resultHref(result);
    if (
      pathname.replace(/\/$/, "") === result.entry.route &&
      result.entry.headingId
    ) {
      window.location.hash = result.entry.headingId;
      revealExample();
      document.getElementById(result.entry.headingId)?.scrollIntoView();
      return;
    }
    router.push(href);
  }

  function onKeyDown(event: React.KeyboardEvent) {
    if (results.length === 0) return;
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActiveIndex((index) => (index + 1) % results.length);
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActiveIndex((index) => (index - 1 + results.length) % results.length);
    } else if (event.key === "Enter") {
      event.preventDefault();
      const result = results[activeIndex] ?? results[0];
      if (result) go(result);
    }
  }

  const activeOptionId =
    results.length > 0 ? `search-option-${activeIndex}` : undefined;
  const showEmptyState =
    entries !== null && terms.length > 0 && results.length === 0;

  return (
    <dialog
      ref={dialogRef}
      data-search
      aria-label="Search documentation"
      onCancel={onClose}
      className="mx-auto mt-4 w-[calc(100%-2rem)] max-w-xl overflow-visible rounded-xl bg-transparent text-ink backdrop:bg-black/20 backdrop:backdrop-blur-[2px] sm:mt-[14vh]"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className="overflow-hidden rounded-xl bg-bg shadow-lg ring-1 ring-border dark:shadow-none">
        <div className="flex items-center gap-3 border-b border-border px-4 focus-within:ring-2 focus-within:ring-inset focus-within:ring-accent/40">
          <MagnifierIcon className="size-4 shrink-0 text-ink-muted" />
          <input
            onKeyDown={onKeyDown}
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setActiveIndex(0);
            }}
            type="text"
            name="documentation-search"
            inputMode="search"
            placeholder="Search documentation…"
            spellCheck={false}
            autoComplete="off"
            autoCorrect="off"
            autoCapitalize="off"
            role="combobox"
            aria-expanded={results.length > 0}
            aria-controls="search-listbox"
            aria-activedescendant={activeOptionId}
            aria-autocomplete="list"
            aria-label="Search documentation"
            className="search-dialog-input min-w-0 w-full bg-transparent py-3.5 text-base text-ink placeholder:text-ink-muted sm:text-sm"
          />
          <button
            type="button"
            onClick={onClose}
            aria-label="Close search"
            className="shrink-0 rounded border border-border bg-surface px-2 py-1 text-xs text-ink-muted hover:text-ink"
          >
            Close
          </button>
        </div>
        <div role="status">
          {loadError && (
            <div className="px-3 py-6 text-center text-sm text-ink-muted">
              Search is unavailable right now.
            </div>
          )}
          {!loadError && entries === null && (
            <div className="px-3 py-6 text-center text-sm text-ink-muted">
              Loading search index…
            </div>
          )}
          {showEmptyState && (
            <div className="px-3 py-6 text-center text-sm text-ink-muted">
              No results for “{query.trim()}”
            </div>
          )}
        </div>
        <div
          ref={listRef}
          id="search-listbox"
          role="listbox"
          aria-label="Search results"
          hidden={results.length === 0}
          className="max-h-[58dvh] overflow-y-auto overscroll-contain p-2 sm:max-h-[50dvh]"
        >
          {results.map((result, index) => {
            const { heading, headingId, pageTitle, sectionLabel } =
              result.entry;
            const file = heading.match(/^(?:app|tests)\/.+\/([^/]+\.py)$/)?.[1];
            const title = file ?? heading;
            const subtitle = headingId ? pageTitle : sectionLabel;
            const active = index === activeIndex;
            const showSnippet =
              terms.length > 0 &&
              !terms.every((term) => heading.toLowerCase().includes(term));
            return (
              // biome-ignore lint/a11y/useKeyWithClickEvents: keyboard handling lives on the combobox input
              <div
                key={resultHref(result)}
                id={`search-option-${index}`}
                role="option"
                aria-selected={active}
                tabIndex={-1}
                onMouseMove={() => setActiveIndex(index)}
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => go(result)}
                className={`cursor-pointer rounded-md px-3 py-2 ${
                  active ? "bg-surface-muted" : ""
                }`}
              >
                <div className="truncate text-sm text-ink-muted">
                  <Highlighted text={subtitle} terms={terms} />
                </div>
                <div className="wrap-anywhere text-base font-medium text-ink sm:text-sm">
                  <Highlighted text={title} terms={terms} />
                </div>
                {showSnippet && result.snippet && (
                  <p className="mt-0.5 line-clamp-2 wrap-anywhere text-base sm:text-sm text-ink-light">
                    <Highlighted text={result.snippet} terms={terms} />
                  </p>
                )}
              </div>
            );
          })}
        </div>

        <div className="flex items-center gap-4 border-t border-border bg-surface px-4 py-2 text-xs text-ink-muted max-sm:hidden">
          <span>
            <kbd className="font-sans">↑↓</kbd> navigate
          </span>
          <span>
            <kbd className="font-sans">↵</kbd> open
          </span>
          <span>
            <kbd className="font-sans">esc</kbd> close
          </span>
        </div>
      </div>
    </dialog>
  );
}

export function SearchButton({ className }: { className?: string }) {
  const [open, setOpen] = useState(false);
  const pathname = usePathname();
  // biome-ignore lint/correctness/useExhaustiveDependencies: a new page can load with a fragment already in its URL
  useEffect(() => {
    revealExample();
    window.addEventListener("hashchange", revealExample);
    return () => window.removeEventListener("hashchange", revealExample);
  }, [pathname]);
  const [isMac, setIsMac] = useState(true);
  const buttonRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    setIsMac(/Mac|iPhone|iPad/.test(navigator.platform));
  }, []);
  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        if (document.querySelector("dialog[open]:not([data-search])")) return;
        event.preventDefault();
        setOpen((value) => !value);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  function close() {
    setOpen(false);
    buttonRef.current?.focus();
  }

  return (
    <>
      <button
        ref={buttonRef}
        data-search-trigger
        type="button"
        onClick={() => setOpen(true)}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-keyshortcuts="Control+k Meta+k"
        className={`relative flex items-center justify-center gap-2 rounded-lg text-sm text-ink-muted hover:text-ink max-sm:size-9 pointer-coarse:before:absolute pointer-coarse:before:-inset-1.5 sm:w-56 sm:border sm:border-border sm:bg-surface sm:px-3 sm:py-1.5 ${className}`}
      >
        <MagnifierIcon className="size-4 shrink-0" />
        <span className="grow text-left max-sm:sr-only">Search docs</span>
        <kbd className="font-sans text-xs max-sm:hidden">
          {isMac ? "⌘" : "Ctrl "}K
        </kbd>
      </button>
      {open && <SearchDialog onClose={close} />}
    </>
  );
}
