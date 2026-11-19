import type { ReactNode } from "react";

// Shared chrome for every page (stage 10). The header navigation holds the public entry links.
export type Item = { id: number; name: string; type?: string };
export const text = (value: unknown) => (value == null ? "" : String(value));
export const list = <T,>(value: unknown) => (Array.isArray(value) ? (value as T[]) : []);
export const user = (data: Readonly<Record<string, unknown>>) => (data.user && typeof data.user === "object" ? data.user as { name: string } : null);
export const hrefFor = (type: string | undefined, id: number) =>
  type === "shelf" ? `/shelves/${id}` : type === "book" ? `/books/${id}` : type === "chapter" ? `/chapters/${id}` : `/pages/${id}`;

export const primary = "inline-flex items-center gap-2 rounded bg-sky-700 px-4 py-2 text-sm font-medium text-white hover:bg-sky-800 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400";
export const secondary = "inline-flex items-center gap-2 rounded border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400";
export const action = "flex w-full items-center gap-2 rounded px-3 py-2 text-left text-sm text-sky-800 hover:bg-sky-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400";
export const danger = "flex w-full items-center gap-2 rounded px-3 py-2 text-left text-sm text-red-700 hover:bg-red-50";
export const entryLink = "text-sky-800 hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-sky-400";

export function Layout({ data, page, children }: { data: Readonly<Record<string, unknown>>; page: string; children: ReactNode }) {
  const account = user(data);
  return (
    <div data-testid={`UI-${page}-page`} className="min-h-screen bg-slate-100 font-sans text-slate-800">
      <header className="bg-sky-800 text-white">
        <div className="mx-auto flex h-16 max-w-7xl items-center gap-6 px-6">
          <a href="/" className="flex items-center gap-2 text-xl font-semibold" aria-label="BookStack home">
            <span aria-hidden="true" className="flex h-8 w-8 items-center justify-center rounded bg-white/20">B</span>
            <span aria-hidden="true">BookStack</span>
          </a>
          <input data-testid="UI-search" type="search" aria-label="Search" placeholder="Search"
            className="h-9 w-72 rounded bg-white/15 px-3 text-sm text-white placeholder-white/70 outline-none focus:bg-white focus:text-slate-900" />
          <nav aria-label="Main" className="ml-auto flex items-center gap-1 text-sm">
            <a href="/shelves" className="rounded px-3 py-2 hover:bg-white/10">Shelves</a>
            <a href="/books" className="rounded px-3 py-2 hover:bg-white/10">Books</a>
            {account ? <a href="/favorites" className="rounded px-3 py-2 hover:bg-white/10">My Favorites</a> : <a href="/login" className="rounded px-3 py-2 hover:bg-white/10">Login</a>}
          </nav>
          {account && (
            <div className="flex items-center gap-3 text-sm">
              <span aria-hidden="true" className="flex h-8 w-8 items-center justify-center rounded-full bg-white/25 font-semibold">{account.name.slice(0, 1)}</span>
              <span>{account.name}</span>
              <button data-testid="UI-logout" type="button" className="rounded px-2 py-1 text-white/80 hover:bg-white/10">Logout</button>
            </div>
          )}
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-6 py-8">{children}</main>
    </div>
  );
}

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`rounded-md bg-white p-6 shadow-sm ${className}`}>{children}</div>;
}

export function EntryList({ name, items, empty, hrefOf }: { name: string; items: Item[]; empty: string; hrefOf: (item: Item) => string }) {
  return (
    <section role="region" aria-label={name} className="mt-4">
      <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-slate-500">{name}</h2>
      {items.length === 0 ? <p className="text-sm text-slate-500">{empty}</p> : (
        <ul className="divide-y divide-slate-200">
          {items.map(item => <li key={`${item.type ?? ""}${item.id}`} className="py-2"><a href={hrefOf(item)} className={entryLink}>{item.name}</a></li>)}
        </ul>
      )}
    </section>
  );
}

export function Tags({ value }: { value: unknown }) {
  const tags = text(value).split(",").map(tag => tag.trim()).filter(Boolean);
  if (!tags.length) return null;
  return <div className="mt-3 flex flex-wrap gap-2">{tags.map(tag => <span key={tag} className="rounded border border-slate-300 bg-slate-50 px-2 py-0.5 text-xs text-slate-600">#{tag}</span>)}</div>;
}

export function Favorite({ data, favorite }: { data: Readonly<Record<string, unknown>>; favorite: boolean }) {
  if (!user(data)) return null;
  return <button data-testid="UI-favorite" type="button" aria-pressed={favorite} className={action}>{favorite ? "Unfavorite" : "Favorite"}</button>;
}

export function Confirm({ data, testid, message }: { data: Readonly<Record<string, unknown>>; testid: string; message: string }) {
  if (data["confirm.open"] !== true) return null;
  return (
    <div role="alertdialog" aria-label="Confirm deletion" className="mt-4 rounded border border-red-200 bg-red-50 p-4">
      <p className="text-sm text-red-800">{message}</p>
      <div className="mt-3 flex gap-2">
        <button data-testid="UI-confirm-cancel" type="button" className={secondary}>Cancel</button>
        <button data-testid={testid} type="button" className="rounded bg-red-700 px-4 py-2 text-sm font-medium text-white hover:bg-red-800">Confirm Delete</button>
      </div>
    </div>
  );
}

// Name / Description / Tags form shared by shelves, books and chapters.
export function MetadataForm({ title, save, saveLabel, cancel, tags = true, error }: { title: string; save: string; saveLabel: string; cancel: string; tags?: boolean; error?: string }) {
  return (
    <Card className="mx-auto max-w-3xl">
      <h1 className="mb-6 text-2xl font-light">{title}</h1>
      {error ? <p role="alert" className="mb-4 rounded bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p> : null}
      <div className="flex flex-col gap-5">
        <div>
          <label htmlFor="form-name" className="mb-1 block text-sm font-medium">Name</label>
          <input id="form-name" data-testid="UI-form-name" className="w-full rounded border border-slate-300 px-3 py-2 text-sm outline-none focus:border-sky-600" />
        </div>
        <div>
          <label htmlFor="form-description" className="mb-1 block text-sm font-medium">Description</label>
          <textarea id="form-description" data-testid="UI-form-description" rows={6} className="w-full rounded border border-slate-300 px-3 py-2 text-sm outline-none focus:border-sky-600" />
        </div>
        {tags && (
          <div>
            <label htmlFor="form-tags" className="mb-1 block text-sm font-medium">Tags</label>
            <input id="form-tags" data-testid="UI-form-tags" placeholder="Comma separated tags" className="w-full rounded border border-slate-300 px-3 py-2 text-sm outline-none focus:border-sky-600" />
          </div>
        )}
      </div>
      <div className="mt-6 flex justify-end gap-2">
        <button data-testid={cancel} type="button" className={secondary}>Cancel</button>
        <button data-testid={save} type="button" className={primary}>{saveLabel}</button>
      </div>
    </Card>
  );
}
