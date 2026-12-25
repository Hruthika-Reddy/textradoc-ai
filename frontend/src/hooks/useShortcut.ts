import { useEffect, useRef } from "react";

import { isModKey } from "@/lib/utils";

interface Options {
  mod?: boolean;
  /** Fire even while typing in an input. */
  allowInInputs?: boolean;
}

/** Register a keyboard shortcut for the lifetime of the component. */
export function useShortcut(key: string, handler: (event: KeyboardEvent) => void, options: Options = {}): void {
  const saved = useRef(handler);
  useEffect(() => {
    saved.current = handler;
  });
  useEffect(() => {
    const listener = (event: KeyboardEvent) => {
      if (event.key.toLowerCase() !== key.toLowerCase()) return;
      if (Boolean(options.mod) !== isModKey(event)) return;
      const target = event.target as HTMLElement | null;
      const typing = target?.closest("input, textarea, select, [contenteditable=true]");
      if (typing && !options.allowInInputs) return;
      event.preventDefault();
      saved.current(event);
    };
    window.addEventListener("keydown", listener);
    return () => window.removeEventListener("keydown", listener);
  }, [key, options.mod, options.allowInInputs]);
}
