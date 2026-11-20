import { useEffect, useState, type ReactNode } from "react";

export type Data = Readonly<Record<string, unknown>>;
export const text = (value: unknown) => (value == null ? "" : String(value));
export const list = <T,>(value: unknown) => (Array.isArray(value) ? (value as T[]) : []);
export const user = (data: Data) => (data.user && typeof data.user === "object" ? data.user as { id: number; name: string; email: string | null; mobile: string | null } : null);
export const primary = "inline-flex items-center justify-center rounded bg-sky-600 px-4 py-2 text-sm font-semibold text-white hover:bg-sky-700 disabled:opacity-50";
export const secondary = "inline-flex items-center justify-center rounded border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-50";
export const input = "w-full rounded border border-slate-300 px-3 py-2 text-sm outline-none focus:border-sky-500";
export const link = "text-sky-700 hover:underline";
export const card = "rounded-lg bg-white p-5 shadow-sm";

// Benchmark dates are Beijing time (UTC+8); the browser clock is installed by the evaluator.
export const beijingToday = () => new Date(Date.now() + 8 * 3600 * 1000).toISOString().slice(0, 10);
export const addDays = (date: string, days: number) => new Date(Date.parse(`${date}T00:00:00Z`) + days * 86400000).toISOString().slice(0, 10);

export function Countdown({ deadline }: { deadline: string }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => { const timer = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(timer); }, []);
  const seconds = Math.max(0, Math.floor((Date.parse(deadline) - now) / 1000));
  return <span role="timer" aria-label="Time remaining" className="font-mono text-lg text-orange-600">{`${String(Math.floor(seconds / 60)).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}`}</span>;
}

function Nav({ data }: { data: Data }) {
  const account = user(data);
  const menu = text(data["nav.menu"]);
  const dropdown = "absolute left-0 top-full z-40 w-56 flex-col rounded border border-slate-200 bg-white py-1 text-sm shadow-lg";
  const item = "block px-4 py-2 text-left hover:bg-slate-50";
  return (
    <nav aria-label="Global navigation" className="bg-white shadow-sm">
      <div className="mx-auto flex h-14 max-w-6xl items-center gap-4 px-4">
        <a href="/" className="text-xl font-bold text-sky-700">ctrip</a>
        <div className="relative">
          <button data-testid="UI-nav-menu" data-value="flights" type="button" aria-expanded={menu === "flights"} className="px-2 py-1 text-sm font-medium hover:text-sky-700">Flights</button>
          <div className={`${dropdown} ${menu === "flights" ? "flex" : "hidden"}`}>
            <a href="/" className={item}>Flight search</a><a href="/status" className={item}>Flight status</a>
          </div>
        </div>
        <div className="relative">
          <button data-testid="UI-nav-menu" data-value="services" type="button" aria-expanded={menu === "services"} className="px-2 py-1 text-sm font-medium hover:text-sky-700">More services</button>
          <div className={`${dropdown} ${menu === "services" ? "flex" : "hidden"}`}>
            <a href="/vouchers" className={item}>Reimbursement vouchers</a><a href="/airports" className={item}>Airport guide</a>
            <a href="/airports/domestic" className={item}>Domestic airport directory</a><a href="/airports/international" className={item}>International airport directory</a>
          </div>
        </div>
        <input type="search" aria-label="Search Ctrip" placeholder="Search destinations, hotels, attractions" className="ml-auto h-9 w-64 rounded-full border border-slate-300 px-4 text-sm" />
        {account ? (
          <div className="group relative">
            <button data-testid="UI-nav-menu" data-value="account" type="button" aria-haspopup="menu" aria-expanded={menu === "account"} className="px-2 py-1 text-sm font-medium">My account</button>
            <div role="menu" aria-label="Account menu" className={`${dropdown} right-0 left-auto ${menu === "account" ? "flex" : "hidden group-hover:flex"}`}>
              <a href="/orders" className={item}>Orders</a><a href="/personal" className={item}>Personal center</a>
              <button data-testid="UI-logout" type="button" role="menuitem" className={item}>Log out</button>
            </div>
          </div>
        ) : (
          <div className="flex items-center gap-3 text-sm"><a href="/login" className={link}>Log in</a><a href="/register" className={link}>Register</a></div>
        )}
      </div>
    </nav>
  );
}

export function Layout({ data, page, children }: { data: Data; page: string; children: ReactNode }) {
  return (
    <div data-testid={`UI-${page}-page`} className="min-h-screen bg-slate-100 font-sans text-slate-800">
      <Nav data={data} />
      <main className="mx-auto max-w-6xl px-4 py-6">{children}</main>
    </div>
  );
}

export function Alert({ message }: { message: string }) {
  return message ? <p role="alert" className="rounded bg-rose-50 px-3 py-2 text-sm text-rose-700">{message}</p> : null;
}
