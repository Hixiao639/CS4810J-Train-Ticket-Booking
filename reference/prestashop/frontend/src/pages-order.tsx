import type { UiPageProps } from "./ui-runtime";
import { artwork, cartOf, input, Layout, link, list, money, Money, primary, secondary, text, user, type Data } from "./layout";

export function CartPage({ data }: UiPageProps) {
  const cart = cartOf(data);
  return (
    <Layout data={data} page="cart">
      <div className="flex gap-6">
        <div className="flex-1 rounded bg-white p-6">
          <h1 className="mb-4 text-xl font-semibold">Shopping cart</h1>
          {cart.items.length === 0 ? <p className="text-sm text-slate-600">Your cart is empty.</p> : (
            <table className="w-full text-sm"><tbody>
              {cart.items.map(item => (
                <tr key={item.id} aria-label={item.name} className="border-b border-slate-200">
                  <td className="py-3"><img alt={item.name} src={artwork({ id: item.productId, name: item.name }, "Front", item.color)} className="h-16 w-16" /></td>
                  <td className="py-3"><div className="font-medium">{item.name}</div><div className="text-xs text-slate-500">Size: {item.size}</div><div className="text-xs text-slate-500">Color: {item.color}</div></td>
                  <td className="py-3"><Money name="Unit price" value={item.price} /></td>
                  <td className="py-3"><div className="flex items-center gap-1">
                    <button data-testid="UI-cart-dec" data-value={String(item.id)} type="button" aria-label="Decrease quantity" className="rounded border border-slate-300 px-2">−</button>
                    <input key={`${item.id}:${item.quantity}`} data-testid="UI-cart-qty" data-item={String(item.id)} type="number" min={1} aria-label="Quantity" defaultValue={item.quantity} className="w-14 rounded border border-slate-300 px-2 py-1 text-center" />
                    <button data-testid="UI-cart-inc" data-value={String(item.id)} type="button" aria-label="Increase quantity" className="rounded border border-slate-300 px-2">+</button>
                  </div></td>
                  <td className="py-3"><Money name="Subtotal" value={item.subtotal} className="font-semibold" /></td>
                  <td className="py-3"><button data-testid="UI-cart-delete" data-value={String(item.id)} type="button" className="text-rose-700">Delete</button></td>
                </tr>
              ))}
            </tbody></table>
          )}
          {text(data["cart.error"]) && <p role="alert" className="mt-3 text-sm text-rose-700">{text(data["cart.error"])}</p>}
          <a href="/category/men" className={`${link} mt-4 inline-block text-sm`}>Continue shopping</a>
        </div>
        <aside className="w-80 shrink-0">
          <section role="region" aria-label="Cart summary" className="space-y-2 rounded bg-white p-6 text-sm">
            <div className="flex justify-between"><span>{cart.count} item(s)</span><Money name="Items subtotal" value={cart.subtotal} /></div>
            <div className="flex justify-between"><span>Shipping</span><Money name="Shipping" value={cart.shipping} /></div>
            {cart.discount > 0 && <div className="flex justify-between text-emerald-700"><span>You save</span><Money name="Discount" value={cart.discount} /></div>}
            <div className="flex justify-between border-t border-slate-200 pt-2 font-semibold"><span>Total (tax incl.)</span><Money name="Total" value={cart.total} /></div>
            <p className="text-xs text-slate-500">Taxes included in all prices.</p>
            <button data-testid="UI-cart-checkout" type="button" disabled={!cart.items.length} className={`${primary} w-full`}>Proceed to checkout</button>
          </section>
        </aside>
      </div>
    </Layout>
  );
}

type Address = { id: number; alias: string; firstName: string; lastName: string; address: string; postalCode: string; city: string; country: string; phone: string };
export const addressLines = (address: Address) => [`${address.firstName} ${address.lastName}`, address.address, `${address.postalCode} ${address.city}`, address.country, address.phone];
const COUNTRIES = ["China", "France", "United States"];

export function AddressForm({ save, cancel }: { save: string; cancel?: string }) {
  const field = (key: string, label: string) => (
    <div key={key}><label htmlFor={`af-${key}`} className="mb-1 block text-sm font-semibold">{label}</label><input id={`af-${key}`} data-testid={`UI-af-${key}`} className={input} /></div>
  );
  return (
    <div className="space-y-3">
      {field("alias", "Alias")}{field("firstName", "First name")}{field("lastName", "Last name")}{field("address", "Address")}{field("postalCode", "Postal code")}{field("city", "City")}
      <div><label htmlFor="af-country" className="mb-1 block text-sm font-semibold">Country</label>
        <select id="af-country" data-testid="UI-af-country" className={input}><option value="">-- please choose --</option>{COUNTRIES.map(country => <option key={country} value={country}>{country}</option>)}</select></div>
      {field("phone", "Phone")}
      <div className="flex gap-2"><button data-testid={save} type="button" className={primary}>Save</button>{cancel && <button data-testid={cancel} type="button" className={secondary}>Cancel</button>}</div>
    </div>
  );
}

function OrderSummary({ data }: { data: Data }) {
  const cart = cartOf(data);
  return (
    <section role="region" aria-label="Order summary" className="space-y-2 rounded bg-white p-6 text-sm">
      <h2 className="font-semibold">Order summary</h2>
      <ul className="space-y-1">{cart.items.map(item => <li key={item.id} className="flex justify-between"><span>{item.quantity} × {item.name}</span><span>{money(item.subtotal)}</span></li>)}</ul>
      <div className="flex justify-between border-t border-slate-200 pt-2"><span>Subtotal</span><Money name="Subtotal" value={cart.subtotal} /></div>
      <div className="flex justify-between"><span>Shipping</span><Money name="Shipping" value={cart.shipping} /></div>
      <div className="flex justify-between font-semibold"><span>Total (tax incl.)</span><Money name="Total" value={cart.total} /></div>
    </section>
  );
}

const STEPS = ["personal", "addresses", "shipping", "payment"];

export function CheckoutPage({ data }: UiPageProps) {
  const account = user(data);
  const step = text(data["co.step"]) || (account ? "addresses" : "personal");
  const at = STEPS.indexOf(step);
  const addresses = list<Address>(data.addresses);
  const selected = text(data["co.address"]);
  const same = data["co.same"] !== false;
  const form = text(data["co.form"]);
  const box = "rounded bg-white p-6 text-sm";
  const chosen = addresses.find(address => String(address.id) === selected);
  return (
    <Layout data={data} page="checkout">
      <div className="flex gap-6">
        <div className="flex-1 space-y-4">
          <section role="region" aria-label="Personal Information" className={box}>
            <h2 className="mb-2 font-semibold">1 Personal Information</h2>
            {account ? <p>Connected as <strong>{account.name}</strong> ({account.email}).</p> : (
              <div className="space-y-2"><p>Order as a guest, or <a href="/login" className={link}>sign in</a> to use your saved addresses.</p>
                <button data-testid="UI-co-personal-continue" type="button" className={primary}>Continue</button></div>
            )}
          </section>
          <section role="region" aria-label="Addresses" className={box}>
            <div className="mb-2 flex items-center justify-between"><h2 className="font-semibold">2 Addresses</h2>
              {at > 1 && <button data-testid="UI-co-edit-step" data-value="addresses" type="button" aria-label="Edit Addresses" className={link}>Edit</button>}</div>
            {step === "addresses" && !form && (
              <div className="space-y-3">
                {addresses.map(address => (
                  <div key={address.id} className="flex items-start gap-3 rounded border border-slate-200 p-3">
                    <input id={`co-address-${address.id}`} data-testid="UI-co-address" type="radio" name="co-address" value={String(address.id)} defaultChecked={selected === String(address.id)} aria-label={address.alias} />
                    <label htmlFor={`co-address-${address.id}`} className="flex-1"><strong>{address.alias}</strong><br />{addressLines(address).map(line => <span key={line} className="block">{line}</span>)}</label>
                    <button data-testid="UI-co-address-edit" data-value={String(address.id)} type="button" aria-label={`Edit address ${address.alias}`} className={link}>Edit</button>
                  </div>
                ))}
                <button data-testid="UI-co-address-new" type="button" className={secondary}>Add new address</button>
                <label className="flex items-center gap-2"><input data-testid="UI-co-same" type="checkbox" defaultChecked={same} aria-label="Use same address" />The delivery address will be used as invoice address</label>
                {text(data["co.error"]) && <p role="alert" className="text-rose-700">{text(data["co.error"])}</p>}
                <button data-testid="UI-co-addresses-continue" type="button" className={primary}>Continue</button>
              </div>
            )}
            {at > 1 && chosen && <p className="text-slate-600">Delivery address: {chosen.alias}, {chosen.address}, {chosen.city}</p>}
          </section>
          {step === "addresses" && !form && !same && (
            <section role="region" aria-label="Invoice address" className={box}>
              <h2 className="mb-2 font-semibold">Invoice address</h2>
              {addresses.map(address => <label key={address.id} className="flex items-center gap-2"><input data-testid="UI-co-invoice" type="radio" name="co-invoice" value={String(address.id)} />{address.alias} — {address.address}</label>)}
            </section>
          )}
          {form && <section className={box}><h2 className="mb-3 font-semibold">{form === "new" ? "New address" : "Update your address"}</h2><AddressForm save="UI-co-address-save" cancel="UI-co-address-cancel" /></section>}
          <section role="region" aria-label="Shipping Method" className={box}>
            <div className="mb-2 flex items-center justify-between"><h2 className="font-semibold">3 Shipping Method</h2>
              {at > 2 && <button data-testid="UI-co-edit-step" data-value="shipping" type="button" aria-label="Edit Shipping Method" className={link}>Edit</button>}</div>
            {step === "shipping" && (
              <div className="space-y-3">
                <label className="flex items-center gap-3 rounded border border-slate-200 p-3"><input data-testid="UI-co-shipping" type="radio" name="co-shipping" value="Delivery" aria-label="Delivery" defaultChecked={text(data["co.shipping"]) === "Delivery"} />
                  <span className="flex-1">Delivery — My carrier, delivery next day!</span><Money name="Shipping cost" value={5} /></label>
                <button data-testid="UI-co-shipping-continue" type="button" className={primary}>Continue</button>
              </div>
            )}
            {at > 2 && <p className="text-slate-600">Carrier: {text(data["co.shipping"]) || "Delivery"}</p>}
          </section>
          <section role="region" aria-label="Payment" className={box}>
            <h2 className="mb-2 font-semibold">4 Payment</h2>
            {step === "payment" && (
              <div className="space-y-3">
                {["Bank wire", "Pay by Check"].map(name => <label key={name} className="flex items-center gap-2"><input data-testid="UI-co-payment" type="radio" name="co-payment" value={name} aria-label={name} defaultChecked={text(data["co.payment"]) === name} />{name}</label>)}
                <div className="flex items-center gap-2"><input data-testid="UI-co-terms" type="checkbox" aria-label="Terms and conditions" defaultChecked={data["co.terms"] === true} />
                  <span>I agree to the <a data-testid="UI-co-terms-link" href="/content/terms" className={link}>Terms and conditions</a> and will adhere to them unconditionally.</span></div>
                {data["co.termsOpen"] === true && <section role="region" aria-label="Terms and conditions" className="rounded bg-slate-50 p-3 text-xs">Orders are processed after payment is received. Goods may be returned within 14 days of delivery in their original condition.</section>}
                {text(data["co.error"]) && <p role="alert" className="text-rose-700">{text(data["co.error"])}</p>}
                <button data-testid="UI-co-place" type="button" disabled={data["co.terms"] !== true || !text(data["co.payment"])} className={primary}>Place order</button>
              </div>
            )}
          </section>
        </div>
        <aside className="w-80 shrink-0"><OrderSummary data={data} /></aside>
      </div>
    </Layout>
  );
}

type Order = { reference: string; placedAt: string; status: string; carrier: string; payment: string; shipping: number; total: number; address: string; items: { name: string; size: string; color: string; price: number; quantity: number }[] };

export function OrderDetails({ order }: { order: Order }) {
  return (
    <section role="region" aria-label="Order details" className="space-y-2 rounded bg-white p-6 text-sm">
      <h2 className="font-semibold">Order details</h2>
      <ul>{order.items.map((item, index) => <li key={index}>{item.name} ({item.size}, {item.color}) — Quantity: {item.quantity} — {money(item.price * item.quantity)}</li>)}</ul>
      <p>Shipping method: {order.carrier}</p><p>Payment method: {order.payment}</p>
      <p className="whitespace-pre-line">Delivery address: {order.address}</p>
      <div className="flex justify-between font-semibold"><span>Total</span><Money name="Total" value={order.total} /></div>
    </section>
  );
}

export function ConfirmationPage({ data }: UiPageProps) {
  const order = (data.order ?? null) as Order | null;
  return (
    <Layout data={data} page="confirmation">
      <div className="space-y-4">
        <div className="rounded bg-white p-6"><h1 className="text-2xl font-semibold text-emerald-700">Order confirmation</h1>
          {order && <section role="region" aria-label="Order reference" className="mt-2 text-sm">Order reference: {order.reference}</section>}</div>
        {order && <OrderDetails order={order} />}
        <button data-testid="UI-confirmation-continue" type="button" className={secondary}>Continue shopping</button>
      </div>
    </Layout>
  );
}
