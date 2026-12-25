"use client";
import { CheckIcon, Square2StackIcon } from "@heroicons/react/16/solid";
import { useEffect, useRef, useState } from "react";

export function CopyButton() {
  const ref = useRef<HTMLButtonElement>(null);
  const [message, setMessage] = useState("");
  useEffect(() => {
    if (!message) return;
    const timer = setTimeout(() => setMessage(""), 2000);
    return () => clearTimeout(timer);
  }, [message]);
  async function copy() {
    const code = ref.current
      ?.closest("[data-code-block]")
      ?.querySelector("pre");
    if (!code) return;
    try {
      await navigator.clipboard.writeText(code.innerText.trimEnd());
      setMessage("Copied");
    } catch {
      const selection = window.getSelection();
      selection?.selectAllChildren(code);
      setMessage("Copy manually");
    }
  }
  return (
    <button
      ref={ref}
      type="button"
      title="Copy code"
      aria-label="Copy code"
      onClick={copy}
      className="icon-button absolute right-2 top-2 bg-surface text-ink-muted"
    >
      <span
        role="status"
        className="absolute right-full whitespace-nowrap rounded bg-surface px-1 font-sans text-sm text-accent empty:hidden"
      >
        {message}
      </span>
      {message === "Copied" ? (
        <CheckIcon className="size-4 fill-accent" />
      ) : (
        <Square2StackIcon className="size-4" />
      )}
    </button>
  );
}
