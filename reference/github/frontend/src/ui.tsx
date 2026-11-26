// Shared widgets and helpers for every page.
import { useEffect, useRef, useState, type ReactNode } from "react";

export const btn = "rounded-md border border-gray-300 bg-gray-50 px-3 py-1 text-sm font-medium hover:bg-gray-100 disabled:cursor-not-allowed disabled:opacity-50";
export const primary = "rounded-md bg-green-700 px-3 py-1 text-sm font-medium text-white hover:bg-green-800 disabled:cursor-not-allowed disabled:opacity-50";
export const danger = "rounded-md border border-red-300 bg-white px-3 py-1 text-sm font-medium text-red-700 hover:bg-red-50";
export const input = "w-full rounded-md border border-gray-300 px-2 py-1 text-sm";
export const card = "rounded-md border border-gray-200 bg-white";
export const linkClass = "text-blue-700 hover:underline";

export function ago(iso: string): string {
  const seconds = Math.max(1, Math.floor((Date.now() - new Date(iso).getTime()) / 1000));
  const units: [number, string][] = [[86400 * 365, "year"], [86400 * 30, "month"], [86400, "day"], [3600, "hour"], [60, "minute"], [1, "second"]];
  for (const [size, name] of units) if (seconds >= size) { const n = Math.floor(seconds / size); return `${n} ${name}${n === 1 ? "" : "s"} ago`; }
  return "just now";
}

export function Message({ text, tone = "error" }: { text: string; tone?: "error" | "ok" }) {
  if (!text) return null;
  return <p role={tone === "error" ? "alert" : "status"} className={`rounded-md px-3 py-2 text-sm ${tone === "error" ? "bg-red-50 text-red-800" : "bg-green-50 text-green-800"}`}>{text}</p>;
}

/** Closes when the user presses outside the referenced element. */
export function useOutside(open: boolean, close: () => void) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const listener = (event: MouseEvent) => { if (!ref.current?.contains(event.target as Node)) close(); };
    const timer = window.setTimeout(() => window.addEventListener("mousedown", listener), 0);
    return () => { window.clearTimeout(timer); window.removeEventListener("mousedown", listener); };
  }, [open, close]);
  return ref;
}

/** Button-based combobox; options exist only while open. */
export function Combo({ label, value, options, onChange }: { label: string; value: string; options: { value: string; label: string }[]; onChange: (v: string) => void }) {
  const [open, setOpen] = useState(false);
  const ref = useOutside(open, () => setOpen(false));
  const current = options.find(o => o.value === value);
  return (
    <div ref={ref} className="relative inline-block min-w-32">
      <button type="button" role="combobox" aria-label={label} aria-expanded={open} aria-haspopup="listbox" className={`${btn} w-full text-left`} onClick={() => setOpen(o => !o)}>
        {current ? current.label : "Select"}
      </button>
      {open && (
        <ul role="listbox" className="absolute z-30 mt-1 w-full rounded-md border border-gray-200 bg-white text-sm shadow">
          {options.map(o => <li key={o.value} role="option" aria-selected={o.value === value} className="cursor-pointer px-3 py-1 hover:bg-blue-50" onClick={() => { onChange(o.value); setOpen(false); }}>{o.label}</li>)}
        </ul>
      )}
    </div>
  );
}

/** Native select whose option text lives in the label attribute, so option names do not add page text. */
export function Select({ label, value, options, onChange }: { label: string; value: string; options: { value: string; label: string }[]; onChange: (v: string) => void }) {
  return (
    <select aria-label={label} value={value} onChange={e => onChange(e.target.value)} className="rounded-md border border-gray-300 bg-white px-2 py-1 text-sm">
      {options.map(o => <option key={o.value} value={o.value} label={o.label} />)}
    </select>
  );
}

export function Dialog({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="fixed inset-0 z-40 flex items-start justify-center bg-black/20 pt-24">
      <div role="dialog" aria-label={title} className="w-96 rounded-md border border-gray-200 bg-white p-4 shadow-xl">
        <h2 className="mb-2 font-semibold">{title}</h2>
        {children}
      </div>
    </div>
  );
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return <label className="block text-sm font-medium">{label}<div className="mt-1 font-normal">{children}</div></label>;
}
