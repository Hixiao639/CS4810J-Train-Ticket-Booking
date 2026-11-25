// Clipboard text known to this page. Reading the system clipboard is asynchronous, so a paste that
// waits for it can observe a later write. Every write made in this page (the app's own copy, or any
// script calling navigator.clipboard.writeText) is remembered synchronously and used by the next
// paste; after the window regains focus the system clipboard is read instead, because another
// application may have changed it.
let known: string | null = null;

const clipboard = typeof navigator !== "undefined" ? navigator.clipboard : undefined;
const original = clipboard?.writeText?.bind(clipboard);
if (clipboard && original) {
  try {
    clipboard.writeText = (text: string) => { known = text; return original(text); };
  } catch { /* read-only in some browsers: fall back to asynchronous reads */ }
}
if (typeof window !== "undefined") window.addEventListener("focus", () => { known = null; });

export function writeClipboard(text: string): void {
  known = text;
  original?.(text).catch(() => undefined);
}

/** Text to paste: the remembered value when there is one, otherwise the system clipboard. */
export function readClipboardSync(): string | null {
  return known;
}

export async function readClipboard(): Promise<string | null> {
  if (known !== null) return known;
  try { return await navigator.clipboard.readText(); } catch { return null; }
}
