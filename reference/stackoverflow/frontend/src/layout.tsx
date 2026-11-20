import type { ReactNode } from "react";

export type Data = Readonly<Record<string, unknown>>;
export type Summary = { id: number; title: string; askedAt: string; modifiedAt: string; views: number; score: number; answers: number; tags: string[]; author: string };
export const text = (value: unknown) => (value == null ? "" : String(value));
export const list = <T,>(value: unknown) => (Array.isArray(value) ? (value as T[]) : []);
export const sessionUser = (data: Data) => (data.user && typeof data.user === "object" ? data.user as { id: number; name: string; email: string } : null);
export const date = (iso: string) => {
  const value = new Date(iso);
  if (Number.isNaN(value.getTime())) return iso;
  const month = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][value.getUTCMonth()];
  return `${month} ${value.getUTCDate()}, ${value.getUTCFullYear()} at ${String(value.getUTCHours()).padStart(2, "0")}:${String(value.getUTCMinutes()).padStart(2, "0")}`;
};
export const capitalize = (value: string) => value.slice(0, 1).toUpperCase() + value.slice(1);

export const btn = "inline-flex items-center rounded border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50";
export const primary = "inline-flex items-center rounded bg-sky-600 px-3 py-2 text-sm font-medium text-white hover:bg-sky-700 disabled:opacity-50";
export const link = "text-sky-700 hover:text-sky-900";
export const tagLink = "rounded bg-sky-100 px-1.5 py-0.5 text-xs text-sky-800 hover:bg-sky-200";
export const input = "w-full rounded border border-slate-300 px-3 py-2 text-sm outline-none focus:border-sky-500 focus:ring-2 focus:ring-sky-100";

// Minimal Markdown for previews and post bodies: paragraphs, **bold**, *italic*, `code`.
export function Markdown({ source }: { source: string }) {
  const inline = (line: string) => line.split(/(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)/g).map((part, index) =>
    part.startsWith("**") && part.endsWith("**") && part.length > 4 ? <strong key={index}>{part.slice(2, -2)}</strong>
      : part.startsWith("`") && part.endsWith("`") && part.length > 2 ? <code key={index} className="rounded bg-slate-100 px-1">{part.slice(1, -1)}</code>
        : part.startsWith("*") && part.endsWith("*") && part.length > 2 ? <em key={index}>{part.slice(1, -1)}</em> : part);
  return <>{source.split(/\n{2,}/).map((paragraph, index) => <p key={index} className="mb-3 whitespace-pre-wrap">{inline(paragraph)}</p>)}</>;
}

const NAV: [string, string][] = [["home", "Home"], ["questions", "Questions"], ["tags", "Tags"], ["users", "Users"], ["badges", "Badges"]];

function Banner({ data }: { data: Data }) {
  const user = sessionUser(data);
  const suggestions = list<{ id: number; title: string }>(data["search.suggestions"]);
  return (
    <header className="sticky top-0 z-30 border-t-4 border-orange-400 bg-white shadow-sm">
      <div className="mx-auto flex h-14 max-w-7xl items-center gap-3 px-4">
        <a href="/" className="flex items-center gap-1 text-lg"><span aria-hidden="true" className="text-orange-500">▤</span><span>stack <b>overflow</b></span><span className="sr-only">Stack Overflow</span></a>
        <button data-testid="UI-products" type="button" className="rounded-full px-3 py-1.5 text-sm text-slate-600 hover:bg-slate-100">Products</button>
        <div className="relative flex-1">
          <form data-testid="UI-search-form" role="search" className="flex">
            <input data-testid="UI-search" type="search" aria-label="Search" placeholder="Search…" autoComplete="off" className={input} />
          </form>
          {text(data["search.text"]) !== "" && suggestions.length > 0 && data["search.open"] !== false && (
            <div role="region" aria-label="Search suggestions" className="absolute left-0 right-0 top-full mt-1 rounded border border-slate-200 bg-white p-2 shadow-lg">
              <ul>{suggestions.map(item => <li key={item.id}><a href={`/questions/${item.id}`} className={`block rounded px-2 py-1 text-sm hover:bg-slate-50 ${link}`}>{item.title}</a></li>)}</ul>
            </div>
          )}
        </div>
        {user ? (
          <div className="flex items-center gap-2">
            <a href={`/users/${user.id}`} className="flex items-center gap-2 rounded px-2 py-1 text-sm hover:bg-slate-100">{user.name}</a>
            <button data-testid="UI-logout" type="button" className={btn}>Log out</button>
          </div>
        ) : (
          <div className="flex items-center gap-2">
            <a href="/login" className="rounded border border-sky-600 bg-sky-50 px-3 py-1.5 text-sm text-sky-700 hover:bg-sky-100">Log in</a>
            <a href="/signup" className="rounded bg-sky-600 px-3 py-1.5 text-sm text-white hover:bg-sky-700">Sign up</a>
          </div>
        )}
      </div>
    </header>
  );
}

function Sidebar({ data }: { data: Data }) {
  const sidebar = (data.sidebar ?? {}) as { watched?: string[]; filters?: { id: number; title: string }[] };
  const box = "mb-4 rounded border border-amber-200 bg-amber-50 text-sm";
  return (
    <aside className="w-72 shrink-0">
      <section role="region" aria-label="The Overflow Blog" className={box}>
        <h2 className="border-b border-amber-200 px-4 py-2 font-semibold">The Overflow Blog</h2>
        <ul className="space-y-2 px-4 py-3">
          <li><a href="https://stackoverflow.blog/2026/07/20/retries-without-regret/" className={link}>Retries without regret: idempotency in practice</a></li>
          <li><a href="https://stackoverflow.blog/2026/07/18/observability-for-flaky-networks/" className={link}>Observability for flaky networks</a></li>
        </ul>
        <h2 className="border-y border-amber-200 px-4 py-2 font-semibold">Featured on Meta</h2>
        <ul className="space-y-2 px-4 py-3"><li><a href="https://meta.stackoverflow.com/" className={link}>Community updates for July 2026</a></li></ul>
      </section>
      <section role="region" aria-label="Watched tags" className="mb-4 rounded border border-slate-200 bg-white text-sm">
        <h2 className="border-b border-slate-200 px-4 py-2 font-semibold">Watched Tags</h2>
        <div className="flex flex-wrap gap-1 px-4 py-3">
          {(sidebar.watched ?? []).length ? (sidebar.watched ?? []).map(tag => <a key={tag} href={`/tags/${encodeURIComponent(tag)}`} className={tagLink}>{tag}</a>) : <span className="text-slate-500">Watch tags to curate your list of questions.</span>}
        </div>
      </section>
      <section role="region" aria-label="Saved filters" className="mb-4 rounded border border-slate-200 bg-white text-sm">
        <h2 className="border-b border-slate-200 px-4 py-2 font-semibold">Custom Filters</h2>
        <ul className="space-y-1 px-4 py-3">
          {(sidebar.filters ?? []).length ? (sidebar.filters ?? []).map(filter => <li key={filter.id}><button data-testid="UI-saved-filter" data-value={String(filter.id)} type="button" className={link}>{filter.title}</button></li>) : <li className="text-slate-500">No saved filters yet.</li>}
        </ul>
      </section>
      <section role="region" aria-label="Hot Network Questions" className="rounded border border-slate-200 bg-white text-sm">
        <h2 className="border-b border-slate-200 px-4 py-2 font-semibold">Hot Network Questions</h2>
        <ul className="space-y-2 px-4 py-3">
          <li><a href="https://softwareengineering.stackexchange.com/" className={link}>When is a retry budget better than a circuit breaker?</a></li>
          <li><a href="https://serverfault.com/" className={link}>Why do idempotency keys expire?</a></li>
        </ul>
      </section>
    </aside>
  );
}

export function Layout({ data, page, current, sidebar = false, children }: { data: Data; page: string; current?: string; sidebar?: boolean; children: ReactNode }) {
  return (
    <div data-testid={`UI-${page}-page`} className="min-h-screen bg-white font-sans text-slate-800">
      <Banner data={data} />
      <div className="mx-auto flex max-w-7xl gap-6 px-4">
        <nav aria-label="Main navigation" className="w-40 shrink-0 border-r border-slate-200 py-6 text-sm">
          <ul>{NAV.map(([id, name]) => (
            <li key={id}><button data-testid="UI-nav" data-value={id} type="button" aria-current={current === id ? "page" : undefined}
              className={`block w-full px-3 py-2 text-left ${current === id ? "border-r-4 border-orange-400 bg-slate-100 font-bold" : "text-slate-600 hover:text-slate-900"}`}>{name}</button></li>
          ))}</ul>
        </nav>
        <main className="min-w-0 flex-1 py-6">{children}</main>
        {sidebar && <div className="py-6"><Sidebar data={data} /></div>}
      </div>
    </div>
  );
}

export function SummaryRow({ question }: { question: Summary }) {
  return (
    <section role="region" aria-label={`Question ${question.title}`} className="flex gap-4 border-b border-slate-200 py-4">
      <div className="w-28 shrink-0 space-y-1 text-right text-sm text-slate-600">
        <div><span role="status" aria-label="Score">{question.score}</span> votes</div>
        <div className={question.answers ? "font-medium text-emerald-700" : ""}><span role="status" aria-label="Answer count">{question.answers}</span> answers</div>
        <div><span role="status" aria-label="View count">{question.views}</span> views</div>
      </div>
      <div className="min-w-0 flex-1">
        <h3 className="text-base"><a href={`/questions/${question.id}`} className={link}>{question.title}</a></h3>
        <div className="mt-2 flex flex-wrap items-center gap-1">
          {question.tags.map(tag => <a key={tag} href={`/tags/${encodeURIComponent(tag)}`} className={tagLink}>{tag}</a>)}
          <span className="ml-auto text-xs text-slate-500">{question.author} asked {date(question.askedAt)}</span>
        </div>
      </div>
    </section>
  );
}

export function Feed({ data, heading, filter = false }: { data: Data; heading: string; filter?: boolean }) {
  const feed = (data.feed ?? {}) as { questions?: Summary[]; hasNext?: boolean };
  const order = text(data["feed.order"]) || "newest";
  return (
    <>
      {filter && data["filter.panel"] === true && <FilterPanel data={data} />}
      <section role="region" aria-label="Question feed">
        <div className="flex items-center justify-between">
          <h1 className="text-2xl">{heading}</h1>
          <button data-testid="UI-ask" type="button" className={primary}>Ask Question</button>
        </div>
        <div className="mt-4 flex items-center justify-end gap-2">
          <div className="flex overflow-hidden rounded border border-slate-300">
            {[["newest", "Newest"], ["active", "Active"]].map(([id, name]) => (
              <button key={id} data-testid="UI-feed-order" data-value={id} type="button" aria-pressed={order === id}
                className={`px-3 py-1.5 text-sm ${order === id ? "bg-slate-200 font-medium" : "bg-white hover:bg-slate-50"}`}>{name}</button>
            ))}
          </div>
          {filter && <button data-testid="UI-filter-toggle" type="button" aria-expanded={data["filter.panel"] === true} className={btn}>Filter</button>}
        </div>
        <div className="mt-2 border-t border-slate-200">{list<Summary>(feed.questions).map(question => <SummaryRow key={question.id} question={question} />)}</div>
        <div className="mt-4 flex justify-end"><button data-testid="UI-feed-next" type="button" disabled={!feed.hasNext} className={btn}>Next page</button></div>
      </section>
    </>
  );
}

function FilterPanel({ data }: { data: Data }) {
  return (
    <section key={text(data["filter.session"])} role="region" aria-label="Filter panel" className="mb-4 rounded border border-slate-300 bg-slate-50 p-4 text-sm">
      <div className="grid grid-cols-3 gap-4">
        <fieldset><legend className="mb-2 font-semibold">Filter by</legend>
          <label className="flex items-center gap-2"><input data-testid="UI-filter-unanswered" type="checkbox" defaultChecked={data["filter.unanswered"] === true} />Unanswered</label>
        </fieldset>
        <div><label htmlFor="filter-sort" className="mb-2 block font-semibold">Sort</label>
          <select id="filter-sort" data-testid="UI-filter-sort" defaultValue={text(data["filter.sort"]) || "newest"} className={input}>
            <option value="newest">Newest</option><option value="active">Active</option><option value="score">Highest score</option>
          </select></div>
        <div><label htmlFor="filter-tags" className="mb-2 block font-semibold">Tags</label>
          <input id="filter-tags" data-testid="UI-filter-tags" defaultValue={text(data["filter.tags"])} placeholder="e.g. python" className={input} /></div>
      </div>
      <div className="mt-4 flex gap-2">
        <button data-testid="UI-filter-apply" type="button" className={primary}>Apply filter</button>
        <button data-testid="UI-filter-save-open" type="button" className={btn}>Save custom filter</button>
      </div>
      {data["filter.dialog"] === true && (
        <div role="dialog" aria-label="Save custom filter" className="mt-4 rounded border border-slate-300 bg-white p-4">
          <label htmlFor="filter-title" className="mb-1 block font-semibold">Filter title</label>
          <input id="filter-title" data-testid="UI-filter-title" className={input} />
          <div className="mt-3 flex gap-2"><button data-testid="UI-filter-save" type="button" className={primary}>Save filter</button>
            <button data-testid="UI-filter-dialog-cancel" type="button" className={btn}>Cancel</button></div>
        </div>
      )}
    </section>
  );
}
