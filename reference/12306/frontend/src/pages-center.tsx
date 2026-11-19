import type { ReactNode } from "react";
import type { UiPageProps } from "./ui-runtime";
import { card, input, Layout, link, list, Message, picture, primary, secondary, text, user, type Data } from "./layout";

function Shell({ data, page, children }: { data: Data; page: string; children: ReactNode }) {
  if (!user(data)) return <Layout data={data} page={page}><p className="text-sm text-slate-500">Loading…</p></Layout>;
  const item = "block py-1 pl-4 text-sm";
  return (
    <Layout data={data} page={page}>
      <div className="flex gap-6">
        <nav aria-label="Personal center menu" className={`${card} w-56 shrink-0 space-y-1 text-sm`}>
          <a href="/center" className="block font-semibold">Personal Center</a>
          <a href="/center/orders/uncompleted" className="block font-semibold">Order center</a><a href="/center/orders/uncompleted" className={item}>Ticket orders</a>
          <a href="/center/info" className="block font-semibold">Personal</a>
          <a href="/center/info" className={item}>User information</a><a href="/center/security" className={item}>Account security</a><a href="/center/mobile" className={item}>Verify mobile number</a>
          <a href="/center/passengers" className="block font-semibold">Information management</a><a href="/center/passengers" className={item}>My Passengers</a>
        </nav>
        <div className="min-w-0 flex-1">{children}</div>
      </div>
    </Layout>
  );
}

export function CenterPage({ data }: UiPageProps) {
  return (
    <Shell data={data} page="center">
      <section role="region" aria-label="Notice" className={`${card} flex items-center gap-4`}>
        <img alt="Notice" src={picture("Notice", "%23f59e0b")} className="h-10" />
        <div className="text-sm"><p>Welcome, <span className="font-semibold">{user(data)?.name}</span></p>
          <p>Plan your next journey: <a href="/results/Beijing/Shanghai/2026-07-21" className={link}>ticket booking</a></p></div>
      </section>
    </Shell>
  );
}

type Order = { id: number; train: { number: string; date: string; fromStation: string; toStation: string; fromCity: string; toCity: string }; passengers: { name: string; passport: string; seat: string; price: number }[]; total: number; status: string };
const TABS: [string, string][] = [["uncompleted", "Uncompleted orders"], ["upcoming", "Upcoming trips"], ["history", "History orders"]];
const EMPTY: Record<string, [string, string]> = {
  uncompleted: ["You don't have uncompleted orders.", "You can book your tickets and plan your trips."],
  upcoming: ["You don't have any bookings or we can't access your bookings at this time.", "You can make travel plans through the ticket reservation function."],
  history: ["You don't have any bookings or we can't access your bookings at this time.", "You can make travel plans through the ticket reservation function."],
};

export function OrdersPage({ data }: UiPageProps) {
  const tab = text(data.orderTab) || "uncompleted";
  const orders = list<Order>(data.orders);
  const refund = (data.refund ?? null) as Order | null;
  const loaded = data["orders.loaded"] === true;
  const rows = orders.flatMap(order => order.passengers.map(passenger => ({ order, passenger })));
  return (
    <Shell data={data} page="orders">
      <div className={`${card} space-y-4`}>
        <div role="tablist" className="flex gap-2">{TABS.map(([key, name]) => <button key={key} data-testid="UI-orders-tab" data-value={key} type="button" role="tab" aria-selected={tab === key} className={`rounded px-3 py-1.5 text-sm ${tab === key ? "bg-blue-600 text-white" : "bg-slate-100"}`}>{name}</button>)}</div>
        {tab !== "uncompleted" && (
          <div key={tab} className="flex flex-wrap items-end gap-3 text-sm">
            <div><label htmlFor="orders-mode" className="block text-xs text-slate-500">Order date type</label>
              <select id="orders-mode" data-testid="UI-orders-mode" defaultValue="booking" className="rounded border border-slate-300 px-2 py-1.5"><option value="booking">Search by booking date</option><option value="departure">Search by departure date</option></select></div>
            <div><label htmlFor="orders-start" className="block text-xs text-slate-500">Start date</label><input id="orders-start" data-testid="UI-orders-start" placeholder="YYYY-MM-DD" className={`${input} w-36`} /></div>
            <div><label htmlFor="orders-end" className="block text-xs text-slate-500">End date</label><input id="orders-end" data-testid="UI-orders-end" placeholder="YYYY-MM-DD" className={`${input} w-36`} /></div>
            <input data-testid="UI-orders-keyword" placeholder="Order number/train number/name" aria-label="Order number/train number/name" className={`${input} w-64`} />
            <button data-testid="UI-orders-search" type="button" className={primary}>Search</button>
          </div>
        )}
        {tab === "history" && <a href="/results/Beijing/Shanghai/2026-07-21" className={`${link} block text-sm`}>Search tickets</a>}
        <Message value={data["orders.error"]} />
        {refund && (
          <section role="region" aria-label="Refund information" className="space-y-2 rounded border border-amber-200 bg-amber-50 p-3 text-sm">
            <p>{refund.train.number} · {refund.train.date} · {refund.train.fromCity} → {refund.train.toCity}</p>
            <p>{`Refund amount: ￥${refund.total.toFixed(2)}`}</p>
            <div className="flex gap-2"><button data-testid="UI-refund-confirm" type="button" className={primary}>Confirm refund</button><button data-testid="UI-refund-close" type="button" className={secondary}>Close</button></div>
          </section>
        )}
        {data["refund.done"] === true && <a href="/center/orders/history" className={`${link} block text-sm`}>View History orders</a>}
        {loaded && rows.length === 0 && (
          <div className="flex flex-col items-center gap-2 py-6 text-sm">
            <img alt="No orders" src={picture("No orders", "%2394a3b8")} className="h-12" />
            <p>{EMPTY[tab][0]}</p><a href="/results/Beijing/Shanghai/2026-07-21" className={link}>{EMPTY[tab][1]}</a>
          </div>
        )}
        {rows.length > 0 && (tab === "history" ? (
          <table aria-label="History orders" className="w-full text-sm">
            <thead><tr>{["Train Information", "Passenger Information", "Seat Information", "Price", "Status", "Total Price"].map(name => <th key={name} scope="col" className="py-1 text-left">{name}</th>)}</tr></thead>
            <tbody>{rows.map(({ order, passenger }) => (
              <tr key={`${order.id}:${passenger.passport}`} className="border-t border-slate-100">
                <td className="py-2"><span className="font-semibold">{order.train.number}</span> <span>{order.train.date}</span> <span>{order.train.fromStation} → {order.train.toStation}</span></td>
                <td>{passenger.name}</td><td>{passenger.seat}</td><td>{`CNY ${passenger.price}`}</td><td>{order.status}</td><td>{`CNY ${order.total}`}</td>
              </tr>))}</tbody>
          </table>
        ) : (
          <table aria-label={TABS.find(([key]) => key === tab)![1]} className="w-full text-sm">
            <thead><tr>{["Train No.", "Departure date", "Departure station", "Arrival station", "Passenger", "Seat", "Price", "Status", "Operation"].map(name => <th key={name} scope="col" className="py-1 text-left">{name}</th>)}</tr></thead>
            <tbody>{rows.map(({ order, passenger }) => (
              <tr key={`${order.id}:${passenger.passport}`} className="border-t border-slate-100">
                <td className="py-2 font-semibold">{order.train.number}</td><td>{order.train.date}</td><td>{order.train.fromStation}</td><td>{order.train.toStation}</td>
                <td>{passenger.name}</td><td>{passenger.seat}</td><td>{`CNY ${passenger.price}`}</td><td>{order.status}</td>
                <td className="space-x-2">
                  {order.status === "Unpaid" && <><button data-testid="UI-order-pay" data-value={String(order.id)} type="button" className={primary}>Pay</button><button data-testid="UI-order-cancel" data-value={String(order.id)} type="button" className={secondary}>Cancel</button></>}
                  {order.status === "Paid" && <button data-testid="UI-order-refund" data-value={String(order.id)} type="button" className={secondary}>Refund</button>}
                </td>
              </tr>))}</tbody>
          </table>
        ))}
      </div>
      {text(data["cancel.order"]) && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40"><div role="dialog" aria-label="Are you sure you want to cancel this order?" className={`${card} w-96 space-y-3`}>
          <p className="text-sm">Are you sure you want to cancel this order?</p>
          <div className="flex justify-end gap-2"><button data-testid="UI-cancel-dismiss" type="button" className={secondary}>Cancel</button><button data-testid="UI-cancel-confirm" type="button" className={primary}>Confirm</button></div>
        </div></div>
      )}
    </Shell>
  );
}

type Profile = { username: string; name: string; gender: string; nationality: string; idType: string; passport: string; email: string; mobile: string; maskedMobile: string; passengerType: string; securityEmail: string };
const label = (id: string, name: string, type = "text", placeholder?: string) => (
  <div key={id}><label htmlFor={id} className="mb-1 block text-xs text-slate-500">{name}</label><input id={id} data-testid={`UI-${id}`} type={type} placeholder={placeholder} autoComplete="off" className={input} /></div>
);

export function InfoPage({ data }: UiPageProps) {
  const profile = (data.profile ?? null) as Profile | null;
  const editing = text(data["info.editing"]);
  const errors = (data["info.errors"] ?? {}) as Record<string, string>;
  const actions = (section: string) => (editing === section
    ? <button data-testid="UI-info-save" data-value={section} type="button" className={primary}>Save</button>
    : <button data-testid="UI-info-edit" data-value={section} type="button" className={secondary}>Edit</button>);
  return (
    <Shell data={data} page="info">
      {profile && (
        <div className="space-y-4 text-sm">
          <section role="region" aria-label="Essential information" className={`${card} space-y-2`}>
            <div className="flex justify-between"><h2 className="font-semibold">Essential information</h2>{actions("essential")}</div>
            <dl className="grid grid-cols-[9rem_1fr] gap-y-1">
              <dt>Account number</dt><dd>{profile.username}</dd><dt>Name</dt><dd>{profile.name}</dd>
              <dt>Gender</dt><dd>{editing === "essential" ? (
                <span role="group" aria-label="Gender" className="flex gap-3">{["Male", "Female"].map(gender => <label key={gender} className="flex items-center gap-1"><input data-testid="UI-info-gender" type="radio" name="info-gender" value={gender} defaultChecked={profile.gender === gender} />{gender}</label>)}</span>
              ) : profile.gender}</dd>
              <dt>Nationality</dt><dd>{profile.nationality}</dd><dt>ID type</dt><dd>{profile.idType}</dd><dt>ID number</dt><dd>{profile.passport}</dd>
            </dl>
            {editing === "essential" && label("info-password", "Password", "password")}
            <Message value={errors.essential} />
          </section>
          <section role="region" aria-label="Contact information" className={`${card} space-y-2`}>
            <div className="flex justify-between"><h2 className="font-semibold">Contact information</h2>{actions("contact")}</div>
            {editing === "contact" ? label("info-email", "Email") : <p>Email: <span>{profile.email}</span></p>}
            <Message value={errors.contact} />
          </section>
          <section role="region" aria-label="Additional information" className={`${card} space-y-2`}>
            <div className="flex justify-between"><h2 className="font-semibold">Additional information</h2>{actions("additional")}</div>
            {editing === "additional" ? (
              <div><label htmlFor="info-type" className="mb-1 block text-xs text-slate-500">Passenger type</label>
                <select id="info-type" data-testid="UI-info-type" defaultValue={profile.passengerType} className={input}><option>Adult</option><option>Child</option></select></div>
            ) : <p>Passenger type: <span>{profile.passengerType}</span></p>}
          </section>
        </div>
      )}
    </Shell>
  );
}

export function SecurityPage({ data }: UiPageProps) {
  const profile = (data.profile ?? null) as Profile | null;
  const editing = data["mailbox.editing"] === true;
  return (
    <Shell data={data} page="security">
      {profile && (
        <div className="space-y-4 text-sm">
          <div className={card}><a href="/center/security/password" className={link}>Login password</a><p className="text-slate-500">Change your password regularly to keep your account safe.</p></div>
          <section role="region" aria-label="Security mailbox" className={`${card} space-y-2`}>
            <div className="flex justify-between"><h2 className="font-semibold">Security mailbox</h2>{!editing && <button data-testid="UI-mailbox-edit" type="button" className={secondary}>Edit</button>}</div>
            {editing ? (
              <div className="space-y-2">
                <p>Current address: {profile.securityEmail}</p>
                {label("mailbox-email", "New e-mail:", "text", "Please enter a new email address.")}{label("mailbox-password", "Confirm your password:", "password", "Correct password input to modify personal information")}
                <div className="flex gap-2"><button data-testid="UI-mailbox-cancel" type="button" className={secondary}>Cancel</button><button data-testid="UI-mailbox-save" type="button" className={primary}>Determine</button></div>
              </div>
            ) : <p>{profile.securityEmail}</p>}
            <Message value={data["mailbox.error"]} />
          </section>
          <section role="region" aria-label="Mobile number" className={`${card} space-y-1`}>
            <h2 className="font-semibold">Mobile number</h2><p>{profile.maskedMobile.replace("(+86) ", "+86 ")}</p><a href="/center/mobile" className={link}>Verify mobile number</a>
          </section>
        </div>
      )}
    </Shell>
  );
}

export function PasswordPage({ data }: UiPageProps) {
  return (
    <Shell data={data} page="password">
      <div className={`${card} max-w-md space-y-3`}>
        <h2 className="font-semibold">Login password</h2>
        {label("pw-current", "Current password:", "password")}{label("pw-new", "New password:", "password")}{label("pw-confirm", "Confirm your password:", "password")}
        <Message value={data["pw.error"]} />
        <div className="flex gap-2"><button data-testid="UI-pw-cancel" type="button" className={secondary}>Cancel</button><button data-testid="UI-pw-save" type="button" className={primary}>Determine</button></div>
      </div>
    </Shell>
  );
}

export function MobilePage({ data }: UiPageProps) {
  const profile = (data.profile ?? null) as Profile | null;
  return (
    <Shell data={data} page="mobile">
      {profile && (
        <div className={`${card} max-w-md space-y-3 text-sm`}>
          <h2 className="font-semibold">Verify mobile number</h2>
          <p>{`Current mobile number: ${profile.maskedMobile}`}</p>
          <div><label htmlFor="mobile-region" className="mb-1 block text-xs text-slate-500">Region code</label><select id="mobile-region" defaultValue="+86" className={input}><option value="+86">(+86)</option><option value="+852">(+852)</option></select></div>
          {label("mobile-new", "new mobile number:", "text", "new mobile number.")}{label("mobile-password", "Confirm your password:", "password", "Please enter the login password")}
          <Message value={data["mobile.error"]} />
          <div className="flex gap-2"><button data-testid="UI-mobile-cancel" type="button" className={secondary}>Cancel</button><button data-testid="UI-mobile-save" type="button" className={primary}>Determine</button></div>
        </div>
      )}
    </Shell>
  );
}

type Passenger = { id: number; name: string; passport: string; mobile: string; idType: string; holder: boolean };

export function PassengersPage({ data }: UiPageProps) {
  const query = text(data["pax.query"]).toLowerCase();
  const passengers = list<Passenger>(data.passengers).filter(passenger => !query || passenger.name.toLowerCase().includes(query) || passenger.passport.toLowerCase().includes(query));
  const selected = list<string>(data["pax.selected"]);
  const dialog = text(data["pax.dialog"]);
  const deletable = passengers.filter(passenger => !passenger.holder);
  return (
    <Shell data={data} page="passengers">
      <div className={`${card} space-y-3`}>
        <div className="flex items-center gap-2">
          <div className="relative"><input data-testid="UI-pax-search" placeholder="Please enter passenger name" aria-label="Please enter passenger name" className={`${input} w-64 pr-8`} />
            <button data-testid="UI-pax-clear" type="button" className="absolute right-2 top-1.5 text-slate-500">×</button></div>
          <button data-testid="UI-pax-search-go" type="button" className={primary}>Search</button>
        </div>
        <table aria-label="My Passengers" className="w-full text-sm">
          <thead><tr>
            <th scope="col" aria-label="All" className="py-1 text-left"><label key={`all:${selected.length}:${deletable.length}`} className="flex items-center gap-1"><input data-testid="UI-pax-all" type="checkbox" aria-label="All" defaultChecked={deletable.length > 0 && deletable.every(passenger => selected.includes(String(passenger.id)))} />All</label></th>
            {["Name", "ID type", "ID number", "Mobile number", "Operation"].map(name => <th key={name} scope="col" className="py-1 text-left">{name}</th>)}</tr></thead>
          <tbody>{passengers.map(passenger => (
            <tr key={`${passenger.id}:${selected.includes(String(passenger.id))}`} className="border-t border-slate-100">
              <td className="py-2">{!passenger.holder && <input data-testid="UI-pax-select" type="checkbox" value={String(passenger.id)} aria-label={`Select ${passenger.passport}`} defaultChecked={selected.includes(String(passenger.id))} />}</td>
              <td>{passenger.name}</td><td>{passenger.idType}</td><td>{passenger.passport}</td><td>{passenger.mobile}</td>
              <td>{!passenger.holder && <button data-testid="UI-pax-delete" data-value={String(passenger.id)} type="button" className={secondary}>Delete</button>}</td>
            </tr>))}</tbody>
        </table>
        <div className="flex gap-2"><button data-testid="UI-pax-add" type="button" className={primary}>Add new passengers</button><button data-testid="UI-pax-batch" type="button" className={secondary}>Batch deletion</button></div>
      </div>
      {dialog === "add" && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40"><div role="dialog" aria-label="Add new passengers" className={`${card} w-[36rem] space-y-3`}>
          <h2 className="font-semibold">Add new passengers</h2>
          <div className="grid grid-cols-2 gap-3 text-sm">
            <div><label htmlFor="pax-nationality" className="mb-1 block text-xs text-slate-500">Nationality</label><select id="pax-nationality" data-testid="UI-pax-nationality" defaultValue="Please select" className={input}><option>Please select</option><option>China</option><option>United States</option></select></div>
            {label("pax-name", "Name")}{label("pax-passport", "Passport number")}{label("pax-expiration", "Passport expiration date")}{label("pax-birth", "Date of birth")}
            <fieldset role="group" aria-label="Gender" className="flex items-center gap-3"><legend className="sr-only">Gender</legend>
              {["Male", "Female"].map(gender => <label key={gender} className="flex items-center gap-1"><input data-testid="UI-pax-gender" type="radio" name="pax-gender" value={gender} />{gender}</label>)}</fieldset>
            {label("pax-email", "Email address")}{label("pax-mobile", "Mobile number")}
            <div><label htmlFor="pax-type" className="mb-1 block text-xs text-slate-500">Passenger type</label><select id="pax-type" data-testid="UI-pax-type" defaultValue="Adult" className={input}><option>Adult</option><option>Child</option></select></div>
          </div>
          <Message value={data["pax.error"]} />
          <div className="flex justify-end gap-2"><button data-testid="UI-pax-dialog-cancel" type="button" className={secondary}>Cancel</button><button data-testid="UI-pax-save" type="button" className={primary}>Determine</button></div>
        </div></div>
      )}
      {(dialog === "delete" || dialog === "batch") && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40"><div role="dialog" aria-label={dialog === "delete" ? "Are you sure you want to delete this passenger?" : "Are you sure you want to delete the selected passengers?"} className={`${card} w-96 space-y-3`}>
          <p className="text-sm">{dialog === "delete" ? "Are you sure you want to delete this passenger?" : "Are you sure you want to delete the selected passengers?"}</p>
          <div className="flex justify-end gap-2"><button data-testid="UI-pax-dialog-cancel" type="button" className={secondary}>Cancel</button><button data-testid="UI-pax-delete-confirm" type="button" className={primary}>Confirm</button></div>
        </div></div>
      )}
    </Shell>
  );
}
