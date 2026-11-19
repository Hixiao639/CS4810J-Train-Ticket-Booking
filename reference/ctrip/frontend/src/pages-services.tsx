import type { UiPageProps } from "./ui-runtime";
import { card, input, Layout, link, list, primary, secondary, text } from "./layout";

type Status = { number: string; date: string; origin: string; destination: string; airline: string; departure: string; arrival: string; status: string; checkIn: string; gate: string; carousel: string };

export function StatusPage({ data }: UiPageProps) {
  const mode = text(data["status.mode"]) || "number";
  const results = (data["status.results"] ?? null) as Status[] | null;
  const history = list<{ label: string }>(data["status.history"]);
  const field = (id: string, label: string, type = "text") => <div><label htmlFor={id} className="block text-xs text-slate-500">{label}</label><input id={id} data-testid={`UI-${id}`} type={type} className={input} /></div>;
  return (
    <Layout data={data} page="status">
      <h1 className="mb-4 text-2xl font-semibold">Flight status</h1>
      <div className={`${card} space-y-3`}>
        <fieldset className="flex gap-4 text-sm"><legend className="sr-only">Query by</legend>
          {[["number", "Flight number"], ["route", "Route"]].map(([value, label]) => <label key={`${value}:${mode}`} className="flex items-center gap-1"><input data-testid="UI-status-mode" type="radio" name="status-mode" value={value} defaultChecked={mode === value} />{label}</label>)}
        </fieldset>
        <div className="flex flex-wrap items-end gap-3">
          {mode === "number" ? field("status-number", "Flight number") : <>{field("status-origin", "Origin")}<button data-testid="UI-status-swap" type="button" aria-label="Swap cities" className={secondary}>⇄</button>{field("status-destination", "Destination")}</>}
          {field("status-date", "Departure date")}
          <button data-testid="UI-status-search" type="button" className={primary}>Search</button>
        </div>
      </div>
      <section role="region" aria-label="Search history" className={`${card} mt-4 text-sm`}>
        <div className="mb-2 flex items-center justify-between"><h2 className="font-semibold">Search history</h2>{history.length > 0 && <button data-testid="UI-status-clear" type="button" className={secondary}>Clear history</button>}</div>
        {history.length === 0 ? <p className="text-slate-500">No search history</p> : <div className="flex flex-wrap gap-2">{history.map(entry => <button key={entry.label} data-testid="UI-status-history" data-value={entry.label} type="button" className={secondary}>{entry.label}</button>)}</div>}
      </section>
      {results && mode === "number" && (
        <section role="region" aria-label="Flight details" className={`${card} mt-4 space-y-3 text-sm`}>
          {results.length === 0 ? <p>No matching flight</p> : results.map(item => (
            <div key={item.number + item.date} className="grid grid-cols-4 gap-3">
              <div><p className="text-xs text-slate-500">Flight</p><p className="font-semibold">{item.number}</p></div>
              <div><p className="text-xs text-slate-500">From</p><p>{item.origin}</p></div>
              <div><p className="text-xs text-slate-500">To</p><p>{item.destination}</p></div>
              <div><p className="text-xs text-slate-500">Status</p><p>{item.status}</p></div>
              <div><p className="text-xs text-slate-500">Check-in counters</p><p>{item.checkIn}</p></div>
              <div><p className="text-xs text-slate-500">Boarding gate</p><p>{item.gate}</p></div>
              <div role="region" aria-label="Baggage carousel"><p className="text-xs text-slate-500">Baggage carousel</p><p>{item.carousel}</p></div>
            </div>
          ))}
        </section>
      )}
      {results && mode === "route" && (
        <section role="region" aria-label="Flight status results" className={`${card} mt-4 text-sm`}>
          {results.length === 0 ? <p>No matching flights</p> : <ul className="divide-y divide-slate-100">{results.map(item => (
            <li key={item.number} aria-label={`Record ${item.number}`} className="grid grid-cols-7 gap-2 py-2">
              <span className="font-semibold">{item.number}</span><span>{item.airline}</span><span>{item.origin}</span><span>{item.destination}</span><span>{item.departure}</span><span>{item.arrival}</span><span>{item.status}</span>
            </li>))}</ul>}
        </section>
      )}
    </Layout>
  );
}

type Voucher = { order: string; date: string; status: string };

export function VouchersPage({ data }: UiPageProps) {
  const tab = text(data["vouchers.tab"]) || "Pending";
  const vouchers = list<Voucher>(data.vouchers).filter(voucher => voucher.status === (tab === "In progress" ? "In progress" : tab));
  const region = tab === "Pending" ? "Pending vouchers" : tab === "Completed" ? "Completed vouchers" : "In-progress vouchers";
  return (
    <Layout data={data} page="vouchers">
      <h1 className="mb-4 text-2xl font-semibold">Reimbursement vouchers</h1>
      <div className={`${card} space-y-4`}>
        <div role="tablist" className="flex gap-2">{["Pending", "In progress", "Completed"].map(name => <button key={name} data-testid="UI-vouchers-tab" data-value={name} type="button" role="tab" aria-selected={tab === name} className={`rounded px-3 py-1.5 text-sm ${tab === name ? "bg-sky-600 text-white" : "bg-slate-100"}`}>{name}</button>)}</div>
        <section role="region" aria-label={region} className="text-sm">
          {vouchers.length === 0 ? <p className="text-slate-500">No vouchers available</p> : <ul className="divide-y divide-slate-100">{vouchers.map(voucher => (
            <li key={voucher.order} aria-label={`Record ${voucher.order}`} className="flex gap-6 py-2"><span>{voucher.order}</span><span>{voucher.date}</span><span>{voucher.status}</span></li>))}</ul>}
          {tab === "Pending" && <button data-testid="UI-vouchers-more" type="button" className={`${link} mt-2`}>View more orders from the past year</button>}
        </section>
        <section role="region" aria-label="Issuance rules" className="rounded bg-slate-50 p-3 text-sm text-slate-600">Itinerary receipts can be issued for orders paid within the last 365 days, after travel is completed.</section>
      </div>
    </Layout>
  );
}

const DOMESTIC: Record<string, string[]> = { B: ["Beijing", "Baotou"], C: ["Chengdu", "Chongqing", "Changchun"], G: ["Guangzhou", "Guilin"], S: ["Shanghai", "Shenzhen"] };

export function AirportsPage({ data }: UiPageProps) {
  const tab = text(data.directory) === "international" ? "international" : "domestic";
  const letter = text(data["airports.letter"]) || "C";
  const intl = "International and Hong Kong, Macau, Taiwan airports";
  return (
    <Layout data={data} page="airports">
      <h1 className="mb-4 text-2xl font-semibold">Airport guide</h1>
      <div className="grid grid-cols-3 gap-4">
        <section role="region" aria-label="Popular airports" className={`${card} text-sm`}><h2 className="mb-2 font-semibold">Popular airports</h2>
          <ul className="space-y-1">{[["beijing-capital", "Beijing Capital Airport"], ["shanghai-pudong", "Shanghai Pudong Airport"], ["guangzhou-baiyun", "Guangzhou Baiyun Airport"]].map(([code, name]) => <li key={code}><a href={`/airport/${code}`} className={link}>{name}</a></li>)}</ul></section>
        <section role="region" aria-label="Today weather" className={`${card} text-sm`}><h2 className="mb-2 font-semibold">Today weather</h2><p>Beijing</p><p>-5°C to 3°C</p><a href="/airport/beijing-capital" className={link}>Boarding process</a></section>
      </div>
      <div className={`${card} mt-4`}>
        <div role="tablist" className="mb-3 flex gap-2">
          {[["domestic", "Domestic airports"], ["international", intl]].map(([value, label]) => <a key={value} href={`/airports/${value}`} role="tab" aria-selected={tab === value} className={`rounded px-3 py-1.5 text-sm ${tab === value ? "bg-sky-600 text-white" : "bg-slate-100"}`}>{label}</a>)}
        </div>
        {tab === "domestic" ? (
          <section role="region" aria-label="Domestic airports" className="text-sm">
            <div className="mb-2 flex gap-1">{Object.keys(DOMESTIC).map(initial => <button key={initial} data-testid="UI-airport-letter" data-value={initial} type="button" aria-pressed={letter === initial} className={secondary}>{initial}</button>)}</div>
            <ul className="flex gap-3">{DOMESTIC[letter].map(city => <li key={city}><a href={`/airport/${city.toLowerCase()}`} className={link}>{city}</a></li>)}</ul>
          </section>
        ) : (
          <section role="region" aria-label={intl} className="text-sm"><ul><li><a href="/airport/hong-kong" className={link}>Hong Kong International Airport</a></li></ul></section>
        )}
      </div>
    </Layout>
  );
}

export function AirportPage({ data }: UiPageProps) {
  const tab = text(data["airport.tab"]) || "Overview";
  return (
    <Layout data={data} page="airport">
      <h1 className="mb-4 text-2xl font-semibold">Beijing Capital Airport</h1>
      <div className={card}>
        <div role="tablist" className="mb-3 flex gap-2">{["Overview", "Transportation", "Phone numbers"].map(name => <button key={name} data-testid="UI-airport-tab" data-value={name} type="button" role="tab" aria-selected={tab === name} className={`rounded px-3 py-1.5 text-sm ${tab === name ? "bg-sky-600 text-white" : "bg-slate-100"}`}>{name}</button>)}</div>
        {tab === "Overview" && <section role="region" aria-label="Airport overview" className="space-y-1 text-sm"><p>Beijing</p><p>3 runways</p><p>China's first national gateway</p></section>}
        {tab === "Transportation" && <section role="region" aria-label="City buses" className="text-sm"><ul><li aria-label="Record Fangzhuang line" className="grid grid-cols-5 gap-2">
          <span className="font-medium">Fangzhuang line</span><span>Fangzhuang</span><span>06:00</span><span>21:00</span><span>30 minutes</span></li></ul></section>}
        {tab === "Phone numbers" && <ul className="text-sm"><li aria-label="Record Medical first aid center" className="flex gap-4"><span>Medical first aid center</span><span>010-64541100</span></li></ul>}
      </div>
    </Layout>
  );
}
