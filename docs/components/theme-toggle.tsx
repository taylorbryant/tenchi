"use client";
import {
  ComputerDesktopIcon,
  MoonIcon,
  SunIcon,
} from "@heroicons/react/20/solid";
import { useEffect, useRef, useState } from "react";
import { useTheme } from "@/components/use-theme";

const options = [
  { value: "light", label: "Light", Icon: SunIcon },
  { value: "dark", label: "Dark", Icon: MoonIcon },
  { value: "system", label: "System", Icon: ComputerDesktopIcon },
] as const;

export function ThemeToggle() {
  const { theme, setTheme } = useTheme();
  const [open, setOpen] = useState(false);
  const field = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    function away(event: Event) {
      if (
        event.target instanceof Node &&
        !field.current?.contains(event.target)
      )
        setOpen(false);
    }
    function key(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setOpen(false);
        trigger.current?.focus();
      }
    }
    document.addEventListener("pointerdown", away);
    document.addEventListener("focusin", away);
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("pointerdown", away);
      document.removeEventListener("focusin", away);
      document.removeEventListener("keydown", key);
    };
  }, [open]);
  return (
    <div className="relative" ref={field}>
      <button
        ref={trigger}
        type="button"
        aria-label="Choose theme"
        title="Choose theme"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className="icon-button"
      >
        <MoonIcon className="size-5 not-dark:hidden" />
        <SunIcon className="size-5 dark:hidden" />
      </button>
      {open && (
        <fieldset className="absolute right-0 top-full z-10 grid min-w-36 rounded-xl bg-bg p-1.5 shadow-lg ring-1 ring-border dark:shadow-none">
          <legend className="sr-only">Appearance</legend>
          {options.map(({ value, label, Icon }) => (
            <button
              type="button"
              key={value}
              className="flex items-center gap-3 rounded-md px-3 py-3 text-left hover:bg-surface aria-pressed:bg-surface-muted aria-pressed:text-accent sm:py-2 sm:text-sm"
              aria-pressed={theme === value}
              onClick={() => {
                setTheme(value);
                setOpen(false);
                trigger.current?.focus();
              }}
            >
              <Icon className="size-5 shrink-0" />
              {label}
            </button>
          ))}
        </fieldset>
      )}
    </div>
  );
}
