import type { UiPageProps } from "./ui-runtime";
import { card, Countdown, Layout, link, list, Message, primary, secondary, text } from "./layout";
import type { Train } from "./pages-search";

type Passenger = { id: number; name: string; passport: string; nationality: string; idType: string; holder: boolean };
type Selection = { passport: string; seat: string; type: string };
const CLASSES: [string, string, number][] = [["Business-class seat", "business-class seat", 32], ["First-class seat", "first-class seat", 24], ["Second-class seat", "second-class seat", 27], ["Standing ticket", "standing ticket", 27]];
const left = (value: number | "Enough") => (value === "Enough" ? "Enough left" : value === 0 ? "None left" : `${value} left`);

export function BookingPage({ data }: UiPageProps) {
  const train = (data.train ?? null) as Train | null;
  const passengers = list<Passenger>(data.passengers);
  const selected = list<Selection>(data["book.selected"]);
  if (!train) return <Layout data={data} page="booking"><p>Loading…</p></Layout>;
  return (
    <Layout data={data} page="booking">
      <section role="region" aria-label="Train Information" className={`${card} space-y-2`}>
        <h2 className="text-lg font-semibold">Train Information:</h2>
        <p className="text-sm">{train.date} <span className="font-semibold">{train.number}</span> {train.fromCity} ({train.fromStation}) {train.departure} → {train.toCity} ({train.toStation}) {train.arrival}</p>
        <ul className="flex flex-wrap gap-4 text-sm">{CLASSES.map(([key, label, off]) => <li key={key}>{`${label} ( ￥${train.seats[key][0].toFixed(1)} ) ${off}% off ${left(train.seats[key][1])}`}</li>)}</ul>
      </section>
      <section className={`${card} mt-4 space-y-3`}>
        <h2 className="text-lg font-semibold">Passenger Information:</h2>
        <div className="flex flex-wrap gap-4 text-sm">{passengers.map(passenger => (
          <label key={`${passenger.passport}:${selected.some(item => item.passport === passenger.passport)}`} className="flex items-center gap-1">
            <input data-testid="UI-book-passenger" type="checkbox" value={passenger.passport} defaultChecked={selected.some(item => item.passport === passenger.passport)} />{passenger.name}</label>))}</div>
        <table aria-label="Booking passengers" className="w-full text-sm">
          <thead><tr>{["Ticket class", "Ticket type", "Name", "ID type", "ID number", "Nationality", "Operation"].map(name => <th key={name} scope="col" className="py-1 text-left">{name}</th>)}</tr></thead>
          <tbody>{selected.map(item => {
            const passenger = passengers.find(entry => entry.passport === item.passport)!;
            return (
              <tr key={item.passport} className="border-t border-slate-100">
                <td><select data-testid="UI-book-seat" data-item={item.passport} aria-label="Ticket class" defaultValue={item.seat} className="rounded border border-slate-300 px-1 py-1">{CLASSES.map(([key]) => <option key={key}>{key}</option>)}</select></td>
                <td><select data-testid="UI-book-type" data-item={item.passport} aria-label="Ticket type" defaultValue={item.type} className="rounded border border-slate-300 px-1 py-1"><option>Adult</option><option>Child</option></select></td>
                <td>{passenger?.name}</td><td>{passenger?.idType}</td><td>{item.passport}</td><td>{passenger?.nationality}</td>
                <td><button data-testid="UI-book-remove" data-value={item.passport} type="button" className={secondary}>Delete</button></td>
              </tr>
            );
          })}</tbody>
        </table>
        <a href="/terms" className={`${link} text-sm`}>I have read and agree to the Terms of Service</a>
        <Message value={data["book.error"]} />
        <div className="flex gap-2"><button data-testid="UI-book-back" type="button" className={secondary}>Previous step</button><button data-testid="UI-place-order" type="button" className={primary}>Place order</button></div>
      </section>
      {data["book.confirm"] === true && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40">
          <div role="dialog" aria-label="Please confirm the following information." className={`${card} w-[32rem] space-y-3`}>
            <h2 className="font-semibold">Please confirm the following information.</h2>
            <p className="text-sm">{train.date} {train.number} {train.fromCity} → {train.toCity}</p>
            <ul className="text-sm">{selected.map(item => <li key={item.passport}>{passengers.find(entry => entry.passport === item.passport)?.name} · {item.seat} · {item.type}</li>)}</ul>
            <div className="flex justify-end gap-2"><button data-testid="UI-confirm-edit" type="button" className={secondary}>Edit</button><button data-testid="UI-confirm-submit" type="button" className={primary}>Confirm</button></div>
          </div>
        </div>
      )}
    </Layout>
  );
}

type Order = { id: number; train: Train; passengers: { name: string; passport: string; seat: string; type: string; price: number }[]; total: number; status: string; remaining: number | null };

export function PaymentPage({ data }: UiPageProps) {
  const order = (data.order ?? null) as Order | null;
  return (
    <Layout data={data} page="payment">
      {order && (
        <div className="space-y-4">
          {order.status === "Unpaid" && order.remaining !== null && (
            <div className={`${card} flex items-center gap-3`}><p className="text-sm">Seats are locked, Time remained to complete your payment:</p><Countdown key={order.id} seconds={order.remaining} /></div>
          )}
          <section role="region" aria-label="Order details" className={`${card} space-y-2 text-sm`}>
            <h2 className="font-semibold">Order details</h2>
            <p>{order.train.date} <span className="font-semibold">{order.train.number}</span> {order.train.fromCity} → {order.train.toCity}</p>
            <table className="w-full"><tbody>{order.passengers.map(passenger => <tr key={passenger.passport}><td>{passenger.name}</td><td>{passenger.passport}</td><td>{passenger.seat}</td><td>{passenger.type}</td><td>{`￥${passenger.price.toFixed(2)}`}</td></tr>)}</tbody></table>
            <p>Status: {order.status}</p>
          </section>
          <section role="region" aria-label="Payment information" className={`${card} space-y-3`}>
            <p className="text-lg font-semibold">{`Total: ￥${order.total.toFixed(2)}`}</p>
            {order.status === "Unpaid" && <div className="flex gap-2"><button data-testid="UI-pay" type="button" className={primary}>Pay</button><button data-testid="UI-pay-cancel" type="button" className={secondary}>Cancel</button></div>}
          </section>
        </div>
      )}
      {text(data["payment.error"]) && <Message value={data["payment.error"]} />}
    </Layout>
  );
}
