// Small accessible widgets: a listbox combobox, popup menus and non-modal dialogs.
import { useEffect, useRef, useState, type ReactNode } from "react";

/** Button-based combobox; its options exist only while open, so option names stay unique on the page. */
export function Combo({ label, value, options, onChange, placeholder = "Select" }: {
  label: string; value: string; options: { value: string; label: string }[]; onChange: (value: string) => void; placeholder?: string;
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => { if (!ref.current?.contains(event.target as Node)) setOpen(false); };
    window.addEventListener("mousedown", close);
    return () => window.removeEventListener("mousedown", close);
  }, [open]);
  const current = options.find(o => o.value === value);
  return (
    <div ref={ref} className="relative inline-block min-w-40">
      <button type="button" role="combobox" aria-label={label} aria-expanded={open} aria-haspopup="listbox"
        className="w-full rounded border border-gray-300 bg-white px-2 py-1 text-left text-sm" onClick={() => setOpen(o => !o)}>
        {current ? current.label : placeholder}
      </button>
      {open && (
        <ul role="listbox" className="absolute z-50 mt-1 max-h-60 w-full overflow-auto rounded border border-gray-300 bg-white text-sm shadow">
          {options.map(o => (
            <li key={o.value} role="option" aria-selected={o.value === value} className="cursor-pointer px-2 py-1 hover:bg-blue-50"
              onClick={() => { onChange(o.value); setOpen(false); }}>{o.label}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

export type MenuItem = { label: string; onSelect: () => void; disabled?: boolean };

/** A popup menu positioned at fixed coordinates; closes on outside press or Escape. */
export function Menu({ items, x, y, label, onClose }: { items: MenuItem[]; x: number; y: number; label: string; onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const close = (event: MouseEvent) => { if (!ref.current?.contains(event.target as Node)) onClose(); };
    const escape = (event: KeyboardEvent) => { if (event.key === "Escape") onClose(); };
    const timer = window.setTimeout(() => window.addEventListener("mousedown", close), 0);
    window.addEventListener("keydown", escape);
    return () => { window.clearTimeout(timer); window.removeEventListener("mousedown", close); window.removeEventListener("keydown", escape); };
  }, [onClose]);
  return (
    <div ref={ref} role="menu" aria-label={label} style={{ left: x, top: y }}
      className="fixed z-50 min-w-48 rounded border border-gray-300 bg-white py-1 text-sm shadow-lg">
      {items.map(item => (
        <button key={item.label} type="button" role="menuitem" disabled={item.disabled}
          className="block w-full px-3 py-1.5 text-left hover:bg-blue-50 disabled:text-gray-400"
          onClick={() => { onClose(); item.onSelect(); }}>{item.label}</button>
      ))}
    </div>
  );
}

/** Non-modal dialog panel: named by its title, placed at the top right so grid cells stay clickable. */
export function Dialog({ title, children, onClose, wide }: { title: string; children: ReactNode; onClose: () => void; wide?: boolean }) {
  useEffect(() => {
    const escape = (event: KeyboardEvent) => { if (event.key === "Escape") onClose(); };
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, [onClose]);
  return (
    <div role="dialog" aria-label={title} className={`fixed right-6 top-24 z-40 rounded-lg border border-gray-300 bg-white p-4 shadow-xl ${wide ? "w-96" : "w-80"}`}>
      <h2 className="mb-3 text-base font-semibold">{title}</h2>
      {children}
    </div>
  );
}

export const buttonClass = "rounded border border-gray-300 bg-white px-3 py-1 text-sm hover:bg-gray-50 disabled:opacity-40";
export const primaryClass = "rounded bg-green-700 px-3 py-1 text-sm font-medium text-white hover:bg-green-800";
export const inputClass = "w-full rounded border border-gray-300 px-2 py-1 text-sm";
