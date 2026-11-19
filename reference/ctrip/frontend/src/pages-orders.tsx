import type { UiPageProps } from "./ui-runtime";
import { Alert, card, Countdown, input, Layout, list, primary, secondary, text } from "./layout";

type Order = { number: string; flight: string; origin: string; destination: string; date: string; total: number; status: string; deadline: string | null; passengers: string[] };
const TABS = ["All orders", "Pending payment", "Not traveled", "Pending review"];

export function OrdersPage({ data }: UiPageProps) {
  const tab = text(data["orders.tab"]) || "All orders";
  const orders = list<Order>(data.orders).filter(order => tab === "All orders" || order.status === tab);
  return (
    <Layout data={data} page="orders">
      <h1 className="mb-4 text-2xl font-semibold">Orders</h1>
      <div className={`${card} space-y-4`}>
        <div role="tablist" className="flex gap-2">{TABS.map(name => <button key={name} data-testid="UI-orders-tab" data-value={name} type="button" role="tab" aria-selected={tab === name} className={`rounded px-3 py-1.5 text-sm ${tab === name ? "bg-sky-600 text-white" : "bg-slate-100"}`}>{name}</button>)}</div>
        <div className="flex gap-2"><label htmlFor="order-number" className="sr-only">Order number</label><input id="order-number" data-testid="UI-order-number" placeholder="Order number" aria-label="Order number" className={`${input} w-72`} />
          <button data-testid="UI-order-search" type="button" className={secondary}>Search orders</button></div>
        <section role="region" aria-label="Order list">
          {orders.length === 0 ? <p className="text-sm text-slate-500">No orders</p> : (
            <ul className="divide-y divide-slate-100">{orders.map(order => (
              <li key={order.number} aria-label={`Record ${order.number}`} className="flex items-center gap-4 py-3 text-sm">
                <span className="w-44">{order.number}</span><span className="w-20 font-semibold">{order.flight}</span><span className="flex-1">{order.origin} → {order.destination} · {order.date}</span>
                <span className="w-20">{`¥${order.total}`}</span><span className="w-32">{order.status}</span>
                {order.status === "Pending payment" && <button data-testid="UI-order-pay" data-value={order.number} type="button" className={primary}>Pay now</button>}
                <button data-testid="UI-order-view" data-value={order.number} type="button" className={secondary}>View details</button>
              </li>
            ))}</ul>
          )}
        </section>
      </div>
    </Layout>
  );
}

export function OrderPage({ data }: UiPageProps) {
  const order = (data.order ?? null) as Order | null;
  return (
    <Layout data={data} page="order">
      <h1 className="mb-4 text-2xl font-semibold">Order details</h1>
      {order && (
        <div className="space-y-4">
          <div className={`${card} text-sm`}>Order number <span className="font-semibold">{order.number}</span></div>
          <section role="region" aria-label="Flight itinerary" className={`${card} space-y-2 text-sm`}>
            <p className="font-semibold">{order.flight}</p><p>{`${order.origin} to ${order.destination}`}</p><p>{order.date}</p>
            <button data-testid="UI-order-rules" type="button" className={secondary}>Refund and change rules</button>
            {data["order.rules"] === true && <div className="space-y-1 rounded bg-slate-50 p-3"><p>Refund fee: ¥100</p><p>Changes allowed before departure</p></div>}
          </section>
          <section role="region" aria-label="Payment status" className={`${card} space-y-2 text-sm`}>
            <p className="font-semibold">{order.status}</p>
            {order.status === "Pending payment" && order.deadline && (
              <>
                <div className="flex items-center gap-2">Time remaining <Countdown deadline={order.deadline} /></div>
                <p className="text-slate-600">Unpaid orders are cancelled when the timer expires</p>
                <div className="flex gap-2"><button data-testid="UI-order-pay" data-value={order.number} type="button" className={primary}>Pay now</button><button data-testid="UI-order-cancel" type="button" className={secondary}>Cancel order</button></div>
              </>
            )}
            <Alert message={text(data["order.error"])} />
          </section>
        </div>
      )}
      {data["order.confirm"] === true && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40"><div role="dialog" aria-label="Cancel order" className={`${card} w-96 space-y-3`}>
          <h2 className="font-semibold">Cancel order</h2><p className="text-sm">Cancel this unpaid order? Seats will be released.</p>
          <div className="flex justify-end gap-2"><button data-testid="UI-cancel-keep" type="button" className={secondary}>Keep order</button><button data-testid="UI-cancel-confirm" type="button" className={primary}>Confirm cancellation</button></div>
        </div></div>
      )}
    </Layout>
  );
}
