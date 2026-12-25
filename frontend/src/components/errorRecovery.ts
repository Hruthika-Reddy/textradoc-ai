const RELOAD_KEY = "documind:chunk-reload-at";
const RELOAD_WINDOW_MS = 30_000;

/** True for "this page's JavaScript could not be downloaded" errors. */
export function isChunkLoadError(error: unknown): boolean {
  const message = error instanceof Error ? error.message : String(error);
  return /dynamically imported module|Importing a module script failed|error loading dynamically imported module|Loading chunk [\w-]+ failed/i.test(
    message,
  );
}

/**
 * Reload the page, but at most once per 30 seconds, so a page that keeps failing
 * shows its error message instead of reloading forever.
 */
export function reloadOnce(
  storage: Pick<Storage, "getItem" | "setItem"> = window.sessionStorage,
  reload: () => void = () => window.location.reload(),
  now: number = Date.now(),
): boolean {
  const last = Number(storage.getItem(RELOAD_KEY) ?? 0);
  if (now - last < RELOAD_WINDOW_MS) return false;
  storage.setItem(RELOAD_KEY, String(now));
  reload();
  return true;
}
