import { useEffect } from "react";
import type { UiPageProps } from "./ui-runtime";
import { card, CITIES, dates, GUIDE, input, Layout, link, list, Message, picture, primary, SearchForm, secondary, text, type Data } from "./layout";

export function HomePage({ data }: UiPageProps) {
  const banner = Number(data.banner) || 1;
  return (
    <Layout data={data} page="home">
      <section role="region" aria-label="Home banners" className={`${card} relative mb-4`}>
        <img alt={`Banner ${banner}`} src={picture(`Banner ${banner}`, ["%232563eb", "%2316a34a", "%23ea580c"][banner - 1])} className="h-40 w-full object-cover" />
        <button data-testid="UI-banner-next" type="button" className={`${secondary} absolute bottom-4 right-4`}>Next banner</button>
      </section>
      <SearchForm data={data} />
      <section role="region" aria-label="Quick Guide" className={`${card} mt-4`}>
        <h2 className="mb-2 font-semibold">Quick Guide</h2>
        <ul className="grid grid-cols-2 gap-1 text-sm">
          {[["ticketing", "book-online"], ["refund", "change-refund"], ["misc", "status"], ["misc", "app"]].map(([slug, qslug]) => {
            const question = GUIDE.flatMap(([category, , questions]) => questions.map(([key, label]) => [category, key, label])).find(([category, key]) => category === slug && key === qslug)!;
            return <li key={qslug}><a href={`/guide/${slug}/${qslug}`} className={link}>{question[2]}</a></li>;
          })}
        </ul>
        <a href="/guide/ticketing" className={`${link} mt-2 inline-block text-sm`}>More</a>
      </section>
    </Layout>
  );
}

type Train = { id: number; number: string; date: string; fromCity: string; toCity: string; fromStation: string; toStation: string; departure: string; arrival: string; duration: number; seats: Record<string, [number, number | "Enough"]> };
type Segment = { number: string; from: string; to: string; departure: string; arrival: string; duration: number; price: number };
type Plan = { id: number; first: Segment; second: Segment; wait: number; total: number };
const minutes = (value: number) => `${Math.floor(value / 60)}h ${value % 60}m`;
const chinese = (city: string) => CITIES.find(([name]) => name === city)?.[1] ?? city;
const INTERVALS: Record<string, [string, string]> = { "00:00-06:00": ["00:00", "06:00"], "06:00-12:00": ["06:00", "12:00"], "12:00-18:00": ["12:00", "18:00"], "18:00-24:00": ["18:00", "24:00"] };

function Segment({ segment }: { segment: Segment }) {
  return (
    <div className="flex flex-wrap gap-3 text-sm">
      <span className="font-semibold">{segment.number}</span><span>{segment.from}</span><span>{segment.departure}</span><span>→</span><span>{segment.to}</span><span>{segment.arrival}</span>
      <span>{minutes(segment.duration)}</span><span>{`CNY ${segment.price}`}</span>
    </div>
  );
}

export function ResultsPage({ data }: UiPageProps) {
  const loaded = data["results.loaded"] === true;
  const from = text(data.fromCity), to = text(data.toCity), date = text(data.travelDate);
  const type = text(data["filter.type"]) || "All", fromStation = text(data["filter.from"]) || "All", toStation = text(data["filter.to"]) || "All", interval = text(data["filter.time"]) || "00:00-24:00";
  const all = list<Train>(data.trains);
  let trains = all.filter(train => (type === "All" || (type === "GCD" ? /^[GCD]/.test(train.number) : !/^[GCD]/.test(train.number)))
    && (fromStation === "All" || train.fromStation === fromStation) && (toStation === "All" || train.toStation === toStation)
    && (!INTERVALS[interval] || (train.departure >= INTERVALS[interval][0] && train.departure < INTERVALS[interval][1])));
  const sort = text(data["sort.key"]), dir = text(data["sort.dir"]);
  if (sort) {
    const key = sort as "departure" | "duration" | "arrival";
    trains = [...trains].sort((a, b) => String(a[key]).localeCompare(String(b[key]), "en", { numeric: true }) * (dir === "desc" ? -1 : 1));
  }
  const planSort = text(data["plans.key"]), planDir = text(data["plans.dir"]);
  let plans = list<Plan>(data.plans);
  if (planSort) {
    const value = (plan: Plan) => planSort === "departure" ? plan.first.departure : planSort === "arrival" ? plan.second.arrival : String(plan.total);
    plans = [...plans].sort((a, b) => value(a).localeCompare(value(b), "en", { numeric: true }) * (planDir === "desc" ? -1 : 1));
  }
  const pickerOpen = text(data.picker) !== "";
  const header = (label: string, key: string) => <th scope="col" className="px-2 py-2 text-left"><button data-testid="UI-sort" data-value={key} type="button" className="font-semibold">{label}</button></th>;
  return (
    <Layout data={data} page="results">
      <SearchForm data={data} />
      {loaded && (
        <>
          <div className="mt-4 flex items-center gap-4 text-sm"><span className="font-semibold">{`${from} (${chinese(from)}) - ${to} (${chinese(to)})`}</span><span>{`${trains.length} results`}</span></div>
          {!pickerOpen && (
            <section role="region" aria-label="Travel dates" className={`${card} mt-3 flex flex-wrap gap-1`}>
              {dates().map(day => <button key={day} data-testid="UI-travel-date" data-value={day} type="button" aria-pressed={day === date} className={`rounded px-2 py-1 text-xs ${day === date ? "bg-blue-600 text-white" : "bg-slate-100"}`}>{day}</button>)}
            </section>
          )}
          <section role="region" aria-label="Filter" className={`${card} mt-3 flex flex-wrap items-center gap-4 text-sm`}>
            <div key={type} role="group" aria-label="Train type" className="flex items-center gap-2">
              <span className="font-semibold">Train type</span>
              {[["All", "All"], ["GCD", "G/C/D"], ["Other", "Other"]].map(([value, label]) => <label key={value} className="flex items-center gap-1"><input data-testid="UI-filter-type" type="checkbox" value={value} defaultChecked={type === value} />{label}</label>)}
            </div>
            <div><label htmlFor="filter-from" className="mr-1">From Station</label><select id="filter-from" data-testid="UI-filter-from" defaultValue={fromStation} className="rounded border border-slate-300 px-2 py-1">
              <option>All</option>{[...new Set(all.map(train => train.fromStation))].map(station => <option key={station}>{station}</option>)}</select></div>
            <div><label htmlFor="filter-to" className="mr-1">To Station</label><select id="filter-to" data-testid="UI-filter-to" defaultValue={toStation} className="rounded border border-slate-300 px-2 py-1">
              <option>All</option>{[...new Set(all.map(train => train.toStation))].map(station => <option key={station}>{station}</option>)}</select></div>
            <div><label htmlFor="filter-time" className="mr-1">Departure time</label><select id="filter-time" data-testid="UI-filter-time" defaultValue={interval} className="rounded border border-slate-300 px-2 py-1">
              {["00:00-24:00", ...Object.keys(INTERVALS)].map(value => <option key={value}>{value}</option>)}</select></div>
          </section>
          {trains.length === 0 ? (
            <div className={`${card} mt-3 flex items-center gap-4`}><img alt="No trains" src={picture("No trains", "%2394a3b8")} className="h-10" />
              <p className="text-sm">sorry, according to your inquiry condition, there is no train at present.</p></div>
          ) : (
            <table aria-label="Train results" className={`${card} mt-3 w-full text-sm`}>
              <thead><tr><th scope="col" className="px-2 py-2 text-left">Train No.</th>{header("Departure Time", "departure")}{header("Travel time", "duration")}{header("Arrival Time", "arrival")}<th scope="col" className="px-2 py-2 text-left">Price</th><th scope="col" /></tr></thead>
              <tbody>{trains.map(train => (
                <tr key={train.id} className="border-t border-slate-100">
                  <td className="px-2 py-2"><span className="font-semibold">{train.number}</span></td>
                  <td className="px-2 py-2"><div>{train.departure}</div><div className="text-xs text-slate-500">{train.fromStation}</div></td>
                  <td className="px-2 py-2">{minutes(train.duration)}</td>
                  <td className="px-2 py-2"><div>{train.arrival}</div><div className="text-xs text-slate-500">{train.toStation}</div></td>
                  <td className="px-2 py-2"><ul>{Object.entries(train.seats).map(([seat, [price, left]]) => <li key={seat}>{`${seat} CNY ${price} · ${left === 0 ? "None" : left === "Enough" ? "Enough" : `${left} left`}`}</li>)}</ul></td>
                  <td className="px-2 py-2"><button data-testid="UI-book" data-value={String(train.id)} type="button" disabled={Object.values(train.seats).every(([, left]) => left === 0)} className={primary}>Book</button></td>
                </tr>
              ))}</tbody>
            </table>
          )}
          {list(data.plans).length > 0 && (
            <section role="region" aria-label="Transfer plans" className={`${card} mt-3 space-y-3`}>
              <div className="flex items-center gap-2 text-sm"><h2 className="font-semibold">Transfer plans</h2>
                {[["Departure Time", "departure"], ["Travel time", "total"], ["Arrival Time", "arrival"]].map(([label, key]) => <button key={key} data-testid="UI-plan-sort" data-value={key} type="button" className={secondary}>{label}</button>)}</div>
              {plans.map(plan => (
                <article key={plan.id} aria-label={`Plan ${plan.first.number}`} className="space-y-1 rounded border border-slate-200 p-3">
                  <Segment segment={plan.first} />
                  <p className="text-xs text-slate-500">{`Transfer waiting ${minutes(plan.wait)}`}</p>
                  <Segment segment={plan.second} />
                  <div className="flex items-center justify-between text-sm"><span>{`Total travel time: ${plan.total} minutes`}</span><button data-testid="UI-plan-book" type="button" className={primary}>Book</button></div>
                </article>
              ))}
            </section>
          )}
        </>
      )}
      {data["quick.open"] === true && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40">
          <div role="dialog" aria-label="Login" className={`${card} w-96 space-y-3`}>
            <div className="flex items-center gap-2"><img alt="Login" src={picture("12306", "%232563eb")} className="h-8" /><h2 className="text-lg font-semibold">Login</h2></div>
            <form data-testid="UI-quick-form" className="space-y-3">
              <input data-testid="UI-quick-account" placeholder="Email/Username/Mobile number" className={input} />
              <input data-testid="UI-quick-password" type="password" placeholder="Password" className={input} />
              <Message value={data["quick.error"]} />
              <button data-testid="UI-quick-login" type="button" className={`${primary} w-full`}>LOGIN</button>
            </form>
            <div className="flex justify-between text-sm"><a href="/recovery" className={link}>Forgot your password</a><a href="/register" className={link}>No account yet? Register now.</a></div>
            <button data-testid="UI-quick-close" type="button" className={secondary}>Close</button>
          </div>
        </div>
      )}
    </Layout>
  );
}

export function GuidePage({ data }: UiPageProps) {
  const slug = text(data.category) || "ticketing";
  const current = GUIDE.find(([key]) => key === slug) ?? GUIDE[0];
  const question = text(data.question);
  useEffect(() => {
    const target = document.getElementById(`q-${question || "top"}`);
    if (target && question) target.scrollIntoView({ block: "center" });
  }, [question, slug]);
  return (
    <Layout data={data} page="guide">
      <h1 className="mb-4 text-2xl font-semibold">Travel guide</h1>
      <div role="tablist" className="mb-4 flex gap-2">{GUIDE.map(([key, name]) => (
        <a key={key} id={`tab-${key}`} href={`/guide/${key}`} role="tab" aria-selected={key === current[0]} aria-controls={`panel-${key}`} className={`rounded px-3 py-1.5 text-sm ${key === current[0] ? "bg-blue-600 text-white" : "bg-white"}`}>{name}</a>))}</div>
      <div id={`panel-${current[0]}`} role="tabpanel" aria-labelledby={`tab-${current[0]}`} className={`${card} space-y-10`}>
        {current[2].map(([key, label]) => (
          <div key={key}><h3 id={`q-${key}`} className="text-lg font-semibold">{label}</h3>
            {Array.from({ length: 6 }, (_, index) => <p key={index} className="mt-2 text-sm text-slate-600">{`Step ${index + 1}: ${label.replace(/\?$/, "")} — follow the on-screen guidance in the 12306 service and keep your identity document ready.`}</p>)}</div>))}
      </div>
    </Layout>
  );
}

function Agreement({ data, privacy }: UiPageProps & { privacy: boolean }) {
  return (
    <Layout data={data} page="agreement">
      <article className={card}><h1 className="mb-3 text-2xl font-semibold">{privacy ? "Privacy Policy" : "Terms of Service"}</h1>
        <p className="text-sm text-slate-600">{privacy ? "12306.cn protects the personal information you provide when registering and booking tickets." : "By using 12306.cn you agree to purchase tickets under the railway passenger transport rules."}</p></article>
    </Layout>
  );
}

export const TermsPage = ({ data }: UiPageProps) => <Agreement data={data} privacy={false} />;
export const PrivacyPage = ({ data }: UiPageProps) => <Agreement data={data} privacy />;
export { type Data, type Train };
