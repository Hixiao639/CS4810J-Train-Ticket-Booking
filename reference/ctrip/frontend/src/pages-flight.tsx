import type { UiPageProps } from "./ui-runtime";
import { addDays, Alert, beijingToday, card, Countdown, input, Layout, list, primary, secondary, text, user, type Data } from "./layout";

type Flight = { id: number; number: string; origin: string; destination: string; date: string; airline: string; stops: string; fare: number; taxes: number; departure: string; arrival: string; onTime: number };
const CITY_GROUPS: Record<string, [string, string][]> = {
  Popular: [["Chengdu", "CTU"], ["Shanghai", "SHA"], ["Beijing", "BJS"], ["Guangzhou", "CAN"]],
  ABCDEF: [["Beijing", "BJS"], ["Chengdu", "CTU"], ["Chongqing", "CKG"], ["Changchun", "CGQ"]],
  GHIJ: [["Guangzhou", "CAN"], ["Hangzhou", "HGH"], ["Harbin", "HRB"], ["Jinan", "TNA"]],
  KLMN: [["Kunming", "KMG"], ["Lhasa", "LXA"], ["Nanjing", "NKG"]],
  PQRSTUVWXYZ: [["Shanghai", "SHA"], ["Shenzhen", "SZX"], ["Xi'an", "SIA"]],
};

function CityDialog({ data }: { data: Data }) {
  const group = text(data["city.group"]) || "Popular";
  return (
    <div role="dialog" aria-label="City selection" className="absolute left-0 top-full z-40 mt-1 w-96 rounded border border-slate-200 bg-white p-3 shadow-lg">
      <div role="tablist" className="mb-2 flex gap-1">
        {Object.keys(CITY_GROUPS).map(name => <button key={name} data-testid="UI-city-group" data-value={name} type="button" role="tab" aria-selected={group === name} className={`rounded px-2 py-1 text-xs ${group === name ? "bg-sky-600 text-white" : "bg-slate-100"}`}>{name}</button>)}
      </div>
      <div role="tabpanel" className="grid grid-cols-4 gap-2">
        {CITY_GROUPS[group].map(([city, code]) => <button key={city} data-testid="UI-city-pick" data-value={`${city} (${code})`} type="button" className="rounded px-2 py-1 text-sm hover:bg-sky-50">{city}</button>)}
      </div>
    </div>
  );
}

// Month grid from the first of the current month; past dates and dates before the bound are disabled.
function Calendar({ data, target }: { data: Data; target: string }) {
  const today = beijingToday();
  const fares = (data.fares ?? {}) as Record<string, number>;
  const minimum = target === "return" ? text(data["search.date"]) || today : today;
  const first = `${today.slice(0, 8)}01`;
  const days = Array.from({ length: 62 }, (_, index) => addDays(first, index));
  return (
    <div role="dialog" aria-label={target === "return" ? "Return calendar" : "Departure calendar"} className="absolute left-0 top-full z-40 mt-1 w-[30rem] rounded border border-slate-200 bg-white p-3 shadow-lg">
      <div className="grid grid-cols-7 gap-1">
        {days.map(day => (
          <button key={day} data-testid="UI-calendar-day" data-value={day} type="button" aria-label={day} disabled={day < minimum}
            className="flex flex-col items-center rounded px-1 py-1 text-xs hover:bg-sky-50 disabled:cursor-not-allowed disabled:text-slate-300">
            <span>{day.slice(5)}</span>{fares[day] ? <span className="text-orange-600">{`¥${fares[day]}`}</span> : <span>&nbsp;</span>}
          </button>
        ))}
      </div>
    </div>
  );
}

function SearchForm({ data, results }: { data: Data; results: boolean }) {
  const trip = text(data["search.trip"]) || "oneway";
  const city = text(data["city.target"]), calendar = text(data["calendar.target"]);
  const nights = trip === "round" && text(data["search.return"]) ? Math.round((Date.parse(text(data["search.return"])) - Date.parse(text(data["search.date"]))) / 86400000) : 0;
  return (
    <form data-testid="UI-search-form" className={`${card} space-y-4`} noValidate>
      <fieldset className="flex gap-4 text-sm"><legend className="sr-only">Trip type</legend>
        {([["oneway", "One way"], ["round", "Round trip"], ["multi", "Multi-city"]] as const).map(([value, label]) => (
          <label key={`${value}:${trip}`} className="flex items-center gap-1"><input data-testid="UI-trip" type="radio" name="trip" value={value} defaultChecked={trip === value} />{label}</label>))}
      </fieldset>
      <div className="flex flex-wrap items-end gap-3">
        <div className="relative"><label htmlFor="search-origin" className="block text-xs text-slate-500">Origin</label>
          <input id="search-origin" data-testid="UI-origin" autoComplete="off" className={`${input} w-44`} />{city === "origin" && <CityDialog data={data} />}</div>
        <button data-testid="UI-swap" type="button" aria-label="Swap cities" className={secondary}>⇄</button>
        <div className="relative"><label htmlFor="search-destination" className="block text-xs text-slate-500">Destination</label>
          <input id="search-destination" data-testid="UI-destination" autoComplete="off" className={`${input} w-44`} />{city === "destination" && <CityDialog data={data} />}</div>
        <div className="relative"><label htmlFor="search-date" className="block text-xs text-slate-500">Departure date</label>
          <input id="search-date" data-testid="UI-date" readOnly value={text(data["search.date"])} className={`${input} w-36 cursor-pointer`} />{calendar === "departure" && <Calendar data={data} target="departure" />}</div>
        {trip === "round" ? (
          <div className="relative"><label htmlFor="search-return" className="block text-xs text-slate-500">Return date</label>
            <input id="search-return" data-testid="UI-return" readOnly value={text(data["search.return"])} className={`${input} w-36 cursor-pointer`} />{calendar === "return" && <Calendar data={data} target="return" />}
            {nights > 0 && <span className="ml-1 text-xs text-slate-500">{`${nights} days`}</span>}</div>
        ) : <button data-testid="UI-add-return" type="button" className={secondary}>Add return</button>}
        <div><label htmlFor="search-cabin" className="block text-xs text-slate-500">Cabin class</label>
          <select id="search-cabin" data-testid="UI-cabin" defaultValue={text(data["search.cabin"]) || "Economy"} className={input}><option>Economy</option><option>Premium economy</option><option>Business</option><option>First</option></select></div>
        <label className="flex items-center gap-1 text-sm"><input data-testid="UI-children" type="checkbox" defaultChecked={data["search.children"] === true} />Traveling with children</label>
        <button data-testid="UI-search-submit" type="submit" className={primary}>{results ? "Update results" : "Search flights"}</button>
      </div>
      <Alert message={text(data["search.error"])} />
    </form>
  );
}

export function HomePage({ data }: UiPageProps) {
  return (
    <Layout data={data} page="home">
      <h1 className="mb-4 text-2xl font-semibold">Ctrip Travel</h1>
      <SearchForm data={data} results={false} />
      <section role="region" aria-label="Search history" className={`${card} mt-4`}>
        <h2 className="mb-2 text-sm font-semibold">Search history</h2>
        <button data-testid="UI-history-route" data-value="Chengdu|Guangzhou|2026-07-21" type="button" className={secondary}>Chengdu - Guangzhou</button>
      </section>
    </Layout>
  );
}

const SORTS: [string, string][] = [["price", "Price: low to high"], ["ontime", "On-time: high to low"], ["departure", "Departure: earliest first"]];

export function ResultsPage({ data }: UiPageProps) {
  const fares = (data.fares ?? {}) as Record<string, number>;
  const date = text(data["search.date"]);
  const start = addDays(date || beijingToday(), -2 + 7 * (Number(data["datebar.offset"]) || 0));
  const airline = text(data["filter.airline"]), sort = text(data["results.sort"]);
  let flights = list<Flight>(data.flights).filter(flight => (data["filter.nonstop"] !== true || flight.stops === "nonstop") && (!airline || flight.airline === airline));
  if (sort === "price") flights = [...flights].sort((a, b) => a.fare - b.fare);
  if (sort === "ontime") flights = [...flights].sort((a, b) => b.onTime - a.onTime);
  if (sort === "departure") flights = [...flights].sort((a, b) => a.departure.localeCompare(b.departure));
  const expanded = text(data["fares.open"]);
  const calendarOpen = text(data["calendar.target"]) !== "";
  return (
    <Layout data={data} page="results">
      <h1 className="mb-4 text-2xl font-semibold">Flight results</h1>
      <SearchForm data={data} results />
      {data["search.children"] === true && <p className="mt-2 text-sm text-slate-600">Children included</p>}
      {!calendarOpen && (
        <section role="region" aria-label="Date bar" className={`${card} mt-4 flex items-center gap-2 overflow-x-auto`}>
          <button data-testid="UI-datebar-shift" data-value="-1" type="button" className={secondary}>Previous week</button>
          {Array.from({ length: 7 }, (_, index) => addDays(start, index)).map(day => (
            <button key={day} data-testid="UI-datebar-day" data-value={day} type="button" aria-label={day} aria-pressed={day === date} className={`flex flex-col items-center rounded px-3 py-1 text-xs ${day === date ? "bg-sky-600 text-white" : "bg-slate-50"}`}>
              <span>{day}</span><span>{fares[day] ? `¥${fares[day]}` : "—"}</span></button>
          ))}
          <button data-testid="UI-datebar-shift" data-value="1" type="button" className={secondary}>Next week</button>
          <button data-testid="UI-monthly" type="button" className={secondary}>More dates</button>
        </section>
      )}
      {data["monthly.open"] === true && (
        <div role="dialog" aria-label="Monthly fares" className={`${card} mt-2 border border-slate-200`}>
          <div className="mb-2 flex justify-between"><h2 className="font-semibold">Monthly fares</h2><button data-testid="UI-monthly-close" type="button" className={secondary}>Close</button></div>
          <div className="grid grid-cols-7 gap-1">{Array.from({ length: 31 }, (_, index) => addDays(`${(date || beijingToday()).slice(0, 8)}01`, index)).map(day => (
            <button key={day} data-testid="UI-datebar-day" data-value={day} type="button" aria-label={day} className="flex flex-col items-center rounded bg-slate-50 px-1 py-1 text-xs"><span>{day.slice(5)}</span><span>{fares[day] ? `¥${fares[day]}` : ""}</span></button>))}</div>
        </div>
      )}
      <div className="mt-4 flex flex-wrap items-center gap-3 text-sm">
        <label className="flex items-center gap-1"><input data-testid="UI-filter-nonstop" type="checkbox" defaultChecked={data["filter.nonstop"] === true} />Nonstop only</label>
        <label className="flex items-center gap-1">Airline <select data-testid="UI-filter-airline" aria-label="Airline" defaultValue={airline} className="rounded border border-slate-300 px-2 py-1">
          <option value="">All airlines</option><option value="China Southern">China Southern</option><option value="Other airline">Other airline</option></select></label>
        {SORTS.map(([value, label]) => <button key={value} data-testid="UI-sort" data-value={value} type="button" aria-pressed={sort === value} className={secondary}>{label}</button>)}
      </div>
      <section role="region" aria-label="Flight list" className="mt-4 space-y-3">
        {flights.length === 0 ? (
          <div className={`${card} text-center`}><p className="text-slate-600">No flights found</p><button data-testid="UI-modify-search" type="button" className={`${secondary} mt-2`}>Modify search</button></div>
        ) : (
          <ul className="space-y-3">{flights.map(flight => (
            <li key={flight.id} aria-label={`Flight ${flight.number}`} className={card}>
              <div className="flex items-center gap-6">
                <div className="w-40"><div className="font-semibold">{flight.number}</div><div className="text-xs text-slate-500">{flight.airline}</div></div>
                <div className="flex-1 text-sm">{flight.departure} {flight.origin} → {flight.arrival} {flight.destination} · {flight.stops === "nonstop" ? "Nonstop" : "1 stop"} · On-time {flight.onTime}%</div>
                <div className="text-lg font-semibold text-orange-600">{`¥${flight.fare}`}</div>
                <button data-testid="UI-fares-toggle" data-value={String(flight.id)} type="button" className={secondary}>{expanded === String(flight.id) ? "Hide fares" : "Show fares"}</button>
              </div>
              {expanded === String(flight.id) && (
                <div role="region" aria-label="Fare options" className="mt-3 border-t border-slate-100 pt-3">
                  <div role="group" aria-label="Economy fare" className="flex items-center gap-4 text-sm">
                    <span className="font-medium">Economy</span><span>{`¥${flight.fare} + taxes ¥${flight.taxes}`}</span><span className="text-slate-500">Free checked baggage 20 kg</span>
                    <p className="text-xs text-sky-700">Refund and change rules</p>
                    <button data-testid="UI-book" data-value={String(flight.id)} type="button" className={`${primary} ml-auto`}>Book</button>
                  </div>
                </div>
              )}
            </li>
          ))}</ul>
        )}
      </section>
    </Layout>
  );
}

type Traveler = { id: number; name: string; idNumber: string };
const EXTRA_LABELS: [string, string, number][] = [["insurance", "Combo insurance", 40], ["baggage", "Extra 10 kg", 60], ["dropoff", "Airport drop-off", 42], ["lounge", "Tianfu T2 lounge", 80]];

export function BookingPage({ data }: UiPageProps) {
  const flight = (data.flight ?? null) as Flight | null;
  const account = user(data);
  const frequent = list<Traveler>(data.frequent), selected = list<string>(data["booking.selected"]), added = list<{ name: string; id: string }>(data["booking.added"]);
  const extras = (data["booking.extras"] ?? {}) as Record<string, boolean>;
  const chosen = [...frequent.filter(traveler => selected.includes(String(traveler.id))).map(traveler => traveler.name), ...added.map(passenger => passenger.name)];
  const passengers = Math.max(1, chosen.length);
  const lines = EXTRA_LABELS.filter(([key]) => extras[key]);
  const total = flight ? passengers * (flight.fare + flight.taxes) + lines.reduce((sum, [, , price]) => sum + price, 0) : 0;
  const errors = (data["booking.errors"] ?? {}) as Record<string, string>;
  if (!flight) return <Layout data={data} page="booking"><p>Loading…</p></Layout>;
  return (
    <Layout data={data} page="booking">
      <h1 className="mb-2 text-2xl font-semibold">Book flight</h1>
      <div className={`${card} mb-4 flex gap-6 text-sm`}><span className="font-semibold">{flight.number}</span><span>{flight.origin} → {flight.destination}</span><span>{flight.date} {flight.departure}</span></div>
      <div className="flex gap-6">
        <div className="flex-1 space-y-4">
          <section role="region" aria-label="Travel reminders" className={card}>
            <div className="flex items-center justify-between"><h2 className="font-semibold">Travel reminders</h2><button data-testid="UI-reminders" type="button" className={secondary}>Show reminder details</button></div>
            {data["booking.reminders"] === true && <ul className="mt-2 list-disc pl-5 text-sm"><li><p>Power banks</p><p className="text-slate-500">Power banks must be carried on board, not checked.</p></li><li><p>Baggage allowance</p><p className="text-slate-500">Economy includes 20 kg of checked baggage.</p></li></ul>}
          </section>
          {account && (
            <section role="region" aria-label="Frequent passengers" className={card}>
              <h2 className="mb-2 font-semibold">Frequent passengers</h2>
              <div className="flex flex-wrap gap-4">{frequent.map(traveler => <label key={traveler.id} className="flex items-center gap-1 text-sm"><input data-testid="UI-frequent" type="checkbox" value={String(traveler.id)} aria-label={traveler.name} defaultChecked={selected.includes(String(traveler.id))} />{traveler.name}</label>)}</div>
            </section>
          )}
          {chosen.length > 0 && (
            <section role="region" aria-label="Selected passengers" className={card}>
              <h2 className="mb-2 font-semibold">Selected passengers</h2>
              <ul className="space-y-1 text-sm">{chosen.map(name => <li key={name} aria-label={`Record ${name}`}>{name}</li>)}</ul>
            </section>
          )}
          <section role="region" aria-label="Passenger details" className={card}>
            <div className="mb-2 flex items-center justify-between"><h2 className="font-semibold">Passenger details</h2><button data-testid="UI-add-passenger" type="button" className={secondary}>Add passenger</button></div>
            <div className="grid grid-cols-2 gap-3">
              <div><label htmlFor="pax-name" className="block text-xs text-slate-500">Full name</label><input id="pax-name" data-testid="UI-pax-name" className={input} /></div>
              <div><label htmlFor="pax-id" className="block text-xs text-slate-500">ID number</label><input id="pax-id" data-testid="UI-pax-id" className={input} /></div>
            </div>
            {errors.passenger && <div className="mt-2"><Alert message={errors.passenger} /></div>}
          </section>
          <section role="region" aria-label="Contact information" className={card}>
            <label htmlFor="contact-mobile" className="block text-xs text-slate-500">Contact mobile</label><input id="contact-mobile" data-testid="UI-contact" className={input} />
            {errors.contact && <div className="mt-2"><Alert message={errors.contact} /></div>}
          </section>
          <section role="region" aria-label="Trip protection" className={card}>
            <div className="flex items-center justify-between"><label className="flex items-center gap-2 text-sm"><input data-testid="UI-extra" type="checkbox" value="insurance" aria-label="Combo insurance" defaultChecked={extras.insurance === true} />Combo insurance ¥40</label>
              <button data-testid="UI-insurance-terms" type="button" className={secondary}>Insurance terms</button></div>
          </section>
          <section role="region" aria-label="Baggage allowance" className={card}>
            <p className="text-sm">Free checked baggage: 20 kg</p>
            <label className="mt-2 flex items-center gap-2 text-sm"><input data-testid="UI-extra" type="checkbox" value="baggage" aria-label="Extra 10 kg" defaultChecked={extras.baggage === true} />Extra 10 kg ¥60</label>
            {extras.baggage && <p className="mt-1 text-sm font-medium">Checked baggage: 30 kg</p>}
          </section>
          <section role="region" aria-label="Airport transfer" className={card}>
            <label htmlFor="pickup" className="block text-xs text-slate-500">Pickup address</label><input id="pickup" data-testid="UI-pickup" className={input} />
            <label className="mt-2 flex items-center gap-2 text-sm"><input data-testid="UI-extra" type="checkbox" value="dropoff" aria-label="Airport drop-off" defaultChecked={extras.dropoff === true} />Airport drop-off</label>
            <p className="mt-1 text-sm">Estimated fare: ¥42</p>
          </section>
          <section role="region" aria-label="Airport services" className={card}>
            <label className="flex items-center gap-2 text-sm"><input data-testid="UI-extra" type="checkbox" value="lounge" aria-label="Tianfu T2 lounge" defaultChecked={extras.lounge === true} />Tianfu T2 lounge ¥80</label>
          </section>
          <div className="space-y-2">
            <label className="flex items-center gap-2 text-sm"><input data-testid="UI-booking-agree" type="checkbox" aria-label="Agree to booking terms" />I have read and agree to the booking terms</label>
            <Alert message={errors.form ?? ""} />
            <button data-testid="UI-submit-order" type="button" className={primary}>Submit order</button>
          </div>
        </div>
        <aside className="w-72 shrink-0">
          <section role="region" aria-label="Fee breakdown" className={`${card} space-y-2 text-sm`}>
            <h2 className="font-semibold">Fee breakdown</h2>
            <p>{`Passengers: ${passengers}`}</p>
            {lines.map(([key, label, price]) => <p key={key}>{`${label}: ¥${price}`}</p>)}
            <p className="text-lg font-semibold text-orange-600">{`Order total: ¥${total}`}</p>
            <button data-testid="UI-fee-details" type="button" className={secondary}>Fee details</button>
            {data["booking.details"] === true && (
              <div role="region" aria-label="Fee details" className="space-y-1 border-t border-slate-100 pt-2">
                <p>{`Ticket: ¥${flight.fare} × ${passengers}`}</p><p>{`Taxes and fees: ¥${flight.taxes} × ${passengers}`}</p>
                {lines.map(([key, label, price]) => <p key={key}>{`${label}: ¥${price}`}</p>)}
              </div>
            )}
          </section>
        </aside>
      </div>
      {data["booking.terms"] === true && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40"><div role="dialog" aria-label="Insurance terms" className={`${card} w-96 space-y-2 text-sm`}>
          <h2 className="font-semibold">Insurance terms</h2><p>Flight delay coverage</p><p>Coverage limit: ¥1000</p><p>How to claim</p><p className="text-slate-500">Submit the delay certificate within 30 days of travel.</p>
          <button data-testid="UI-insurance-close" type="button" className={secondary}>Close</button></div></div>
      )}
      {data["booking.dialog"] === true && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40"><div role="dialog" aria-label="Add passenger" className={`${card} w-96 space-y-3`}>
          <h2 className="font-semibold">Add passenger</h2>
          <div><label htmlFor="dlg-name" className="block text-xs text-slate-500">Full name</label><input id="dlg-name" data-testid="UI-dlg-name" className={input} /></div>
          <div><label htmlFor="dlg-id" className="block text-xs text-slate-500">ID number</label><input id="dlg-id" data-testid="UI-dlg-id" className={input} /></div>
          <Alert message={errors.dialog ?? ""} />
          <div className="flex justify-end gap-2"><button data-testid="UI-dlg-cancel" type="button" className={secondary}>Cancel</button><button data-testid="UI-dlg-save" type="button" className={primary}>Save passenger</button></div>
        </div></div>
      )}
    </Layout>
  );
}

type Order = { number: string; flight: string; origin: string; destination: string; date: string; total: number; status: string; deadline: string | null };

export function PaymentPage({ data }: UiPageProps) {
  const order = (data.order ?? null) as Order | null;
  return (
    <Layout data={data} page="payment">
      <h1 className="mb-4 text-2xl font-semibold">Payment</h1>
      {order && (
        <div className={`${card} space-y-3`}>
          <p className="text-sm">Order <span>{order.number}</span></p>
          <p className="font-semibold">{order.flight}</p>
          <p className="text-sm">{order.origin} → {order.destination} · {order.date}</p>
          <p className="text-lg font-semibold text-orange-600">{`¥${order.total}`}</p>
          {order.status === "Pending payment" && order.deadline && (
            <>
              <div className="flex items-center gap-2 text-sm">Time remaining <Countdown deadline={order.deadline} /></div>
              <p className="text-sm text-slate-600">Unpaid orders are cancelled when the timer expires</p>
              <fieldset className="flex gap-4 text-sm"><legend className="sr-only">Payment method</legend>
                {["Alipay", "WeChat Pay", "Bank card"].map(method => <label key={method} className="flex items-center gap-1"><input data-testid="UI-pay-method" type="radio" name="method" value={method} />{method}</label>)}</fieldset>
              <Alert message={text(data["payment.error"])} />
              <button data-testid="UI-pay" type="button" className={primary}>Pay now</button>
            </>
          )}
          {order.status !== "Pending payment" && <p role="status" className="rounded bg-emerald-50 px-3 py-2 text-emerald-700">{order.status === "Not traveled" ? "Payment successful" : order.status}</p>}
        </div>
      )}
    </Layout>
  );
}
