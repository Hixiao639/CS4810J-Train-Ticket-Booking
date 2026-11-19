import type { UiPageProps } from "./ui-runtime";
import { input, Layout, link, list, money, Money, primary, secondary, text, user, type Product } from "./layout";
import { AddressForm, addressLines, OrderDetails } from "./pages-order";

const field = (testid: string, label: string, type = "text") => (
  <div key={testid}><label htmlFor={testid} className="mb-1 block text-sm font-semibold">{label}</label><input id={testid} data-testid={testid} type={type} className={input} /></div>
);

export function LoginPage({ data }: UiPageProps) {
  const show = data["login.show"] === true;
  return (
    <Layout data={data} page="login">
      <div className="mx-auto max-w-md rounded bg-white p-6">
        <h1 className="mb-4 text-xl font-semibold">Log in to your account</h1>
        <form data-testid="UI-login-form" className="space-y-3" noValidate>
          {field("UI-login-email", "Email", "email")}
          <div><label htmlFor="UI-login-password" className="mb-1 block text-sm font-semibold">Password</label>
            <div className="flex gap-2"><input id="UI-login-password" data-testid="UI-login-password" type={show ? "text" : "password"} className={input} />
              <button data-testid="UI-login-show" type="button" className={secondary}>{show ? "HIDE" : "SHOW"}</button></div></div>
          <label className="flex items-center gap-2 text-sm"><input data-testid="UI-login-remember" type="checkbox" />Remember me</label>
          {text(data["login.error"]) && <p role="alert" className="text-sm text-rose-700">{text(data["login.error"])}</p>}
          <button data-testid="UI-login-submit" type="submit" className={`${primary} w-full`}>Sign in</button>
        </form>
        <div className="mt-4 space-y-1 text-center text-sm"><a href="/password-recovery" className={link}>Forgot your password?</a><br /><a href="/registration" className={link}>No account? Create one here</a></div>
      </div>
    </Layout>
  );
}

export function RegistrationPage({ data }: UiPageProps) {
  return (
    <Layout data={data} page="registration">
      <div className="mx-auto max-w-lg space-y-3 rounded bg-white p-6">
        <h1 className="text-xl font-semibold">Create an account</h1>
        <fieldset className="flex gap-4 text-sm"><legend className="mb-1 font-semibold">Social title</legend>
          {["Mr.", "Mrs."].map(title => <label key={title} className="flex items-center gap-1"><input data-testid="UI-reg-title" type="radio" name="reg-title" value={title} />{title}</label>)}</fieldset>
        {field("UI-reg-first", "First name")}{field("UI-reg-last", "Last name")}{field("UI-reg-email", "Email", "email")}{field("UI-reg-password", "Password", "password")}{field("UI-reg-birthdate", "Birthdate")}
        {([["offers", "Receive offers"], ["newsletter", "Newsletter"], ["terms", "Terms"]] as const).map(([key, label]) =>
          <label key={key} className="flex items-center gap-2 text-sm"><input data-testid={`UI-reg-${key}`} type="checkbox" aria-label={label} />{label === "Terms" ? "I agree to the terms and conditions and the privacy policy" : label === "Newsletter" ? "Sign up for our newsletter" : "Receive offers from our partners"}</label>)}
        {text(data["reg.error"]) && <p role="alert" className="text-sm text-rose-700">{text(data["reg.error"])}</p>}
        <button data-testid="UI-reg-save" type="button" className={primary}>Save</button>
      </div>
    </Layout>
  );
}

export function RecoveryPage({ data }: UiPageProps) {
  return (
    <Layout data={data} page="recovery">
      <div className="mx-auto max-w-md space-y-3 rounded bg-white p-6">
        <h1 className="text-xl font-semibold">Forgot your password?</h1>
        <p className="text-sm text-slate-600">Please enter the email address you used to register. You will receive a temporary link to reset your password.</p>
        {field("UI-recovery-email", "Email", "email")}
        <button data-testid="UI-recovery-send" type="button" className={primary}>Send</button>
        {text(data["recovery.message"]) && <p role="status" aria-label="Password reset confirmation" className="rounded bg-emerald-50 p-3 text-sm text-emerald-800">{text(data["recovery.message"])}</p>}
      </div>
    </Layout>
  );
}

export function AccountPage({ data }: UiPageProps) {
  const account = user(data);
  return (
    <Layout data={data} page="account">
      <h1 className="mb-4 text-2xl font-semibold">My account</h1>
      <section role="region" aria-label="Account overview" className="rounded bg-white p-6">
        <p className="mb-4 text-sm">Welcome back, {account?.name ?? ""}</p>
        <div className="grid grid-cols-4 gap-4 text-center text-sm">
          <a href="/my-account/information" className={secondary}>Information</a><a href="/my-account/addresses" className={secondary}>Addresses</a>
          <a href="/my-account/orders" className={secondary}>Order history and details</a><a href="/my-account/wishlists" className={secondary}>Wishlist</a>
        </div>
      </section>
    </Layout>
  );
}

export function InformationPage({ data }: UiPageProps) {
  return (
    <Layout data={data} page="information">
      <div className="max-w-lg space-y-3 rounded bg-white p-6">
        <h1 className="text-xl font-semibold">Your personal information</h1>
        {field("UI-info-email", "Email", "email")}{field("UI-info-current", "Current password", "password")}{field("UI-info-next", "New password", "password")}
        {text(data["info.error"]) && <p role="alert" className="text-sm text-rose-700">{text(data["info.error"])}</p>}
        {text(data["info.notice"]) && <p role="status" aria-label="Profile update" className="rounded bg-emerald-50 p-3 text-sm text-emerald-800">{text(data["info.notice"])}</p>}
        <button data-testid="UI-info-save" type="button" className={primary}>Save</button>
      </div>
    </Layout>
  );
}

type Address = { id: number; alias: string; firstName: string; lastName: string; address: string; postalCode: string; city: string; country: string; phone: string };

export function AddressesPage({ data }: UiPageProps) {
  return (
    <Layout data={data} page="addresses">
      <h1 className="mb-4 text-2xl font-semibold">Your addresses</h1>
      <div className="grid grid-cols-3 gap-4">
        {list<Address>(data.addresses).map(address => (
          <article key={address.id} aria-label={address.alias} className="rounded bg-white p-4 text-sm">
            <h2 className="mb-2 font-semibold">{address.alias}</h2>
            {addressLines(address).map(line => <p key={line}>{line}</p>)}
            <div className="mt-3 flex gap-3"><button data-testid="UI-address-update" data-value={String(address.id)} type="button" className={link}>Update</button>
              <button data-testid="UI-address-delete" data-value={String(address.id)} type="button" className="text-rose-700">Delete</button></div>
          </article>
        ))}
      </div>
      <button data-testid="UI-address-create" type="button" className={`${primary} mt-4`}>Create new address</button>
    </Layout>
  );
}

export function AddressFormPage({ data }: UiPageProps) {
  return (
    <Layout data={data} page="address-form">
      <div className="max-w-lg rounded bg-white p-6">
        <h1 className="mb-4 text-xl font-semibold">{text(data["af.id"]) ? "Update your address" : "New address"}</h1>
        {text(data["af.error"]) && <p role="alert" className="mb-3 text-sm text-rose-700">{text(data["af.error"])}</p>}
        <AddressForm save="UI-address-save" />
      </div>
    </Layout>
  );
}

type Order = { reference: string; placedAt: string; status: string; carrier: string; payment: string; shipping: number; total: number; address: string; items: { name: string; size: string; color: string; price: number; quantity: number }[] };

export function OrdersPage({ data }: UiPageProps) {
  return (
    <Layout data={data} page="orders">
      <h1 className="mb-4 text-2xl font-semibold">Order history</h1>
      <section role="region" aria-label="Order history" className="rounded bg-white p-4">
        <table className="w-full text-sm">
          <thead><tr className="text-left text-slate-500"><th>Order reference</th><th>Products</th><th>Date</th><th>Total price</th><th>Status</th><th>Invoice</th><th /></tr></thead>
          <tbody>{list<Order>(data.orders).map(order => (
            <tr key={order.reference} aria-label={order.reference} className="border-t border-slate-200">
              <td className="py-2">{order.reference}</td><td>{order.items.map(item => item.name).join(", ")}</td><td>{order.placedAt.slice(0, 10)}</td>
              <td><Money name="Total" value={order.total} /></td><td>{order.status}</td>
              <td><a href={`/api/orders/${order.reference}/invoice`} download={`invoice-${order.reference}.pdf`} className={link}>PDF</a></td>
              <td className="space-x-3"><a href={`/my-account/orders/${order.reference}`} className={link}>Details</a><a data-testid="UI-reorder" data-value={order.reference} href="/cart" className={link}>Reorder</a></td>
            </tr>
          ))}</tbody>
        </table>
      </section>
    </Layout>
  );
}

export function OrderPage({ data }: UiPageProps) {
  const order = (data.order ?? null) as Order | null;
  return <Layout data={data} page="order">{order && <><h1 className="mb-4 text-2xl font-semibold">Order {order.reference} from {order.placedAt.slice(0, 10)}</h1><OrderDetails order={order} /></>}</Layout>;
}

type Wishlist = { id: number; name: string; count: number };

function WishlistDialog({ title, testid }: { title: string; testid: string }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40">
      <div role="dialog" aria-modal="true" aria-label={title} className="w-96 space-y-3 rounded bg-white p-6">
        <h2 className="font-semibold">{title}</h2>
        <div><label htmlFor="wl-name" className="mb-1 block text-sm font-semibold">Name</label><input id="wl-name" data-testid="UI-wl-name" className={input} /></div>
        <div className="flex justify-end gap-2"><button data-testid="UI-wl-cancel" type="button" className={secondary}>Cancel</button><button data-testid={testid} type="button" className={primary}>Save</button></div>
      </div>
    </div>
  );
}

export function WishlistsPage({ data }: UiPageProps) {
  const dialog = text(data["wl.dialog"]);
  return (
    <Layout data={data} page="wishlists">
      <div className="mb-4 flex items-center justify-between"><h1 className="text-2xl font-semibold">My wishlists</h1><button data-testid="UI-wl-create" type="button" className={primary}>Create new wishlist</button></div>
      <ul className="space-y-2">{list<Wishlist>(data.wishlists).map(wishlist => (
        <li key={wishlist.id} aria-label={wishlist.name} className="flex items-center gap-4 rounded bg-white p-4 text-sm">
          <a href={`/my-account/wishlists/${wishlist.id}`} className={`${link} flex-1`}>{wishlist.name}</a><span className="text-slate-500">{wishlist.count} product(s)</span>
          <button data-testid="UI-wl-edit" data-value={String(wishlist.id)} type="button" className={link}>Edit</button>
          <button data-testid="UI-wl-delete" data-value={String(wishlist.id)} type="button" className="text-rose-700">Delete</button>
        </li>
      ))}</ul>
      {dialog === "create" && <WishlistDialog title="Create new wishlist" testid="UI-wl-save" />}
      {dialog === "edit" && <WishlistDialog title="Rename wishlist" testid="UI-wl-save" />}
    </Layout>
  );
}

export function WishlistPage({ data }: UiPageProps) {
  const wishlist = (data.wishlist ?? null) as { id: number; name: string; products: Product[] } | null;
  return (
    <Layout data={data} page="wishlist">
      {wishlist && <>
        <h1 className="mb-4 text-2xl font-semibold">{wishlist.name}</h1>
        {wishlist.products.length === 0 && <p className="text-sm text-slate-600">This wishlist is empty.</p>}
        <ul className="space-y-2">{wishlist.products.map(product => (
          <li key={product.id} aria-label={product.name} className="flex items-center gap-4 rounded bg-white p-4 text-sm">
            <a href={`/product/${product.id}`} className={`${link} flex-1`}>{product.name}</a><span>{money(product.price)}</span>
            <button data-testid="UI-wl-add" data-value={String(product.id)} type="button" className={primary}>Add to cart</button>
            <button data-testid="UI-wl-remove" data-value={String(product.id)} type="button" className="text-rose-700">Remove</button>
          </li>
        ))}</ul>
      </>}
    </Layout>
  );
}
