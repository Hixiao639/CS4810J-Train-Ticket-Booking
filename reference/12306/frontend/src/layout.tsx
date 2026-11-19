import { useEffect, useState, type ReactNode } from "react";

export type Data = Readonly<Record<string, unknown>>;
export const text = (value: unknown) => (value == null ? "" : String(value));
export const list = <T,>(value: unknown) => (Array.isArray(value) ? (value as T[]) : []);
export const user = (data: Data) => (data.user && typeof data.user === "object" ? data.user as { id: number; name: string } : null);
export const primary = "inline-flex items-center justify-center rounded bg-blue-600 px-4 py-2 text-sm font-semibold text-white hover:bg-blue-700 disabled:opacity-50";
export const secondary = "inline-flex items-center justify-center rounded border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50";
export const input = "w-full rounded border border-slate-300 px-3 py-2 text-sm outline-none focus:border-blue-500";
export const link = "text-blue-700 hover:underline";
export const card = "rounded bg-white p-5 shadow-sm";
const img = (label: string, color: string) => `data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='120' height='40'><rect width='120' height='40' rx='6' fill='${color}'/><text x='10' y='26' fill='white' font-size='14'>${label}</text></svg>`;
export const picture = img;

export const GUIDE: [string, string, [string, string][]][] = [
  ["ticketing", "Ticketing", [["book-online", "How to book tickets online?"], ["pay", "How to pay for tickets?"], ["seats", "How to choose seats?"], ["children", "How to buy tickets for children?"]]],
  ["refund", "Endorsement and refund", [["change-refund", "How to change or refund tickets?"], ["refund-fee", "How are refund fees calculated?"], ["endorse", "How to endorse a ticket?"], ["refund-time", "When will my refund arrive?"]]],
  ["misc", "Miscellaneous", [["status", "How to check train status?"], ["app", "How to use 12306 mobile app?"], ["luggage", "What luggage can I carry?"], ["lost", "How to report lost items?"]]],
];

export function Countdown({ seconds }: { seconds: number }) {
  const [end] = useState(() => Date.now() + seconds * 1000);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => { const timer = setInterval(() => setNow(Date.now()), 500); return () => clearInterval(timer); }, []);
  const left = Math.max(0, Math.round((end - now) / 1000));
  return <div role="region" aria-label="Payment countdown" className="font-mono text-2xl text-orange-600">{`${String(Math.floor(left / 60)).padStart(2, "0")}:${String(left % 60).padStart(2, "0")}`}</div>;
}

function Header({ data }: { data: Data }) {
  const account = user(data);
  const drop = "absolute left-0 top-full z-40 hidden rounded border border-slate-200 bg-white p-3 text-sm text-slate-800 shadow-lg group-hover:block";
  return (
    <header className="bg-white shadow-sm">
      <div className="mx-auto flex h-16 max-w-6xl items-center gap-4 px-4">
        <img alt="12306 logo" src={img("12306", "%232563eb")} className="h-10" />
        <div className="ml-auto flex items-center gap-4 text-sm">
          {account ? (<><span className="text-slate-600">{account.name}</span><button data-testid="UI-sign-out" type="button" role="link" className={link}>Sign Out</button></>)
            : (<><a href="/login" className={link}>Login</a><a href="/register" className={link}>Register</a></>)}
          <div className="group relative">
            <a href="/center" className={link}>My 12306</a>
            {account && (
              <div role="region" aria-label="My 12306 quick entries" className={`${drop} left-auto right-0 w-44`}>
                <a href="/center/orders/uncompleted" className="block py-1">Order center</a><a href="/center/info" className="block py-1">User information</a>
                <a href="/center/security" className="block py-1">Account security</a><a href="/center/passengers" className="block py-1">My passengers</a>
              </div>
            )}
          </div>
        </div>
      </div>
      <nav aria-label="Main" className="bg-blue-700 text-white">
        <div className="mx-auto flex max-w-6xl gap-2 px-4 text-sm">
          <a href="/" className="px-4 py-2 hover:bg-blue-800">Home</a>
          <div className="group relative"><a href="/results/Beijing/Shanghai/2026-07-21" className="block px-4 py-2 hover:bg-blue-800">Booking</a>
            <div className={`${drop} w-36`}><a href="/results/Beijing/Shanghai/2026-07-21" className="block py-1">Tickets</a><a href="/center/orders/upcoming" className="block py-1">Refund</a></div></div>
          <div className="group relative"><a href="/guide/ticketing" className="block px-4 py-2 hover:bg-blue-800">Travel guide</a>
            <div role="region" aria-label="Travel guide categories" className={`${drop} w-[46rem]`}>
              <div className="grid grid-cols-3 gap-4">{GUIDE.map(([slug, name, questions]) => (
                <section key={slug} role="region" aria-label={name}><h3 className="mb-1 font-semibold">{name}</h3>
                  <ul>{questions.map(([qslug, question]) => <li key={qslug}><a href={`/guide/${slug}/${qslug}`} className="block py-0.5 hover:text-blue-700">{question}</a></li>)}</ul>
                  <a href={`/guide/${slug}`} className="mt-1 block text-blue-700">More</a></section>
              ))}</div>
            </div></div>
        </div>
      </nav>
    </header>
  );
}

export function Layout({ data, page, children }: { data: Data; page: string; children: ReactNode }) {
  return (
    <div data-testid={`UI-${page}-page`} className="min-h-screen bg-slate-100 font-sans text-slate-800">
      <Header data={data} />
      <main className="mx-auto max-w-6xl px-4 py-6">
        {text(data.flash) && <p role="status" className="mb-4 rounded bg-emerald-50 px-3 py-2 text-sm text-emerald-700">{text(data.flash)}</p>}
        {children}
      </main>
    </div>
  );
}

export const Message = ({ value }: { value: unknown }) => (text(value) ? <p role="alert" className="rounded bg-rose-50 px-3 py-2 text-sm text-rose-700">{text(value)}</p> : null);

export const CITIES: [string, string, string, string][] = [["Shanghai", "上海", "shanghai", "PQRST"], ["Beijing", "北京", "beijing", "ABCDE"], ["Yancheng", "盐城", "yancheng", "UVWXYZ"], ["Lhasa", "拉萨", "lhasa", "KLMNO"]];
export const dates = () => Array.from({ length: 15 }, (_, index) => new Date(Date.parse("2026-07-21T00:00:00Z") + index * 86400000).toISOString().slice(0, 10));

function Picker({ data, target }: { data: Data; target: string }) {
  const query = text(data["picker.query"]).trim().toLowerCase();
  const tab = text(data["picker.tab"]) || "Popular";
  const button = (city: string, chinese: string) => <button key={city} data-testid="UI-city-pick" data-value={city} type="button" className="rounded px-2 py-1 text-sm hover:bg-blue-50">{`${city} (${chinese})`}</button>;
  if (query) {
    const matches = CITIES.filter(([city, chinese, pinyin]) => pinyin.startsWith(query) || city.toLowerCase().startsWith(query) || chinese.includes(query));
    return (
      <div className="absolute left-0 top-full z-40 mt-1 w-72 rounded border border-slate-200 bg-white p-3 shadow-lg">
        <h3 className="mb-1 text-xs font-semibold text-slate-500">Top destinations</h3>
        <div className="flex flex-col items-start">{matches.map(([city, chinese]) => button(city, chinese))}</div>
      </div>
    );
  }
  return (
    <div data-testid={`UI-picker-${target}`} className="absolute left-0 top-full z-40 mt-1 w-96 rounded border border-slate-200 bg-white p-3 shadow-lg">
      <div role="tablist" className="mb-2 flex gap-1">{["Popular", "ABCDE", "FGHIJ", "KLMNO", "PQRST", "UVWXYZ"].map(name => (
        <button key={name} data-testid="UI-picker-tab" data-value={name} type="button" role="tab" aria-selected={tab === name} className={`rounded px-2 py-1 text-xs ${tab === name ? "bg-blue-600 text-white" : "bg-slate-100"}`}>{name}</button>))}</div>
      <div role="tabpanel" className="flex flex-wrap gap-1">{CITIES.filter(([, , , group]) => tab === "Popular" ? true : group === tab).map(([city, chinese]) => button(city, chinese))}</div>
    </div>
  );
}

export function SearchForm({ data }: { data: Data }) {
  const picker = text(data.picker);
  return (
    <section role="region" aria-label="Ticket search" className={`${card} space-y-3`}>
      <div className="flex flex-wrap items-end gap-3">
        <div className="relative"><input data-testid="UI-from" placeholder="From" autoComplete="off" className={`${input} w-44`} />{picker === "from" && <Picker data={data} target="from" />}</div>
        <div className="relative"><input data-testid="UI-to" placeholder="To" autoComplete="off" className={`${input} w-44`} />{picker === "to" && <Picker data={data} target="to" />}</div>
        <div className="relative"><label htmlFor="search-date" className="block text-xs text-slate-500">Date</label>
          <input id="search-date" data-testid="UI-date" autoComplete="off" placeholder="YYYY-MM-DD" className={`${input} w-40`} />
          {picker === "date" && (
            <div className="absolute left-0 top-full z-40 mt-1 grid w-96 grid-cols-5 gap-1 rounded border border-slate-200 bg-white p-3 shadow-lg">
              {dates().map(day => <button key={day} data-testid="UI-date-pick" data-value={day} type="button" className="rounded px-1 py-1 text-xs hover:bg-blue-50">{day}</button>)}
            </div>
          )}</div>
        <button data-testid="UI-search" type="button" className={primary}>Search</button>
      </div>
      <Message value={data["search.error"]} />
    </section>
  );
}
