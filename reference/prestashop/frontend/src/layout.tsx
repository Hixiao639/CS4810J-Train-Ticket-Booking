import type { ReactNode } from "react";

export type Data = Readonly<Record<string, unknown>>;
export type Combination = { id: number; size: string; color: string; price: number; regularPrice: number; stock: number };
export type Product = { id: number; name: string; category: string; brand: string; composition: string; reference: string; description: string; features: string; position: number;
  popular: boolean; price: number; regularPrice: number; inStock: boolean; sizes: string[]; colors: string[]; combinations: Combination[] };
export type CartItem = { id: number; quantity: number; combinationId: number; size: string; color: string; price: number; regularPrice: number; productId: number; name: string; subtotal: number };
export type Cart = { items: CartItem[]; count: number; subtotal: number; discount: number; shipping: number; total: number };
export const text = (value: unknown) => (value == null ? "" : String(value));
export const list = <T,>(value: unknown) => (Array.isArray(value) ? (value as T[]) : []);
export const money = (value: number) => `$${value.toFixed(2)}`;
export const user = (data: Data) => (data.user && typeof data.user === "object" ? data.user as { id: number; name: string; email: string } : null);
export const cartOf = (data: Data): Cart => (data.cart && typeof data.cart === "object" ? data.cart as Cart : { items: [], count: 0, subtotal: 0, discount: 0, shipping: 0, total: 0 });
export const primary = "inline-flex items-center justify-center rounded bg-sky-600 px-4 py-2 text-sm font-semibold uppercase text-white hover:bg-sky-700 disabled:cursor-not-allowed disabled:opacity-50";
export const secondary = "inline-flex items-center justify-center rounded border border-slate-300 bg-white px-4 py-2 text-sm text-slate-700 hover:bg-slate-50";
export const input = "w-full rounded border border-slate-300 px-3 py-2 text-sm outline-none focus:border-sky-500";
export const link = "text-sky-700 hover:underline";

// Product artwork: front/back shirt silhouettes in the product's first color, as data URIs.
export function artwork(product: { id: number; name: string }, side: "Front" | "Back" = "Front", color = "White") {
  const fill = color === "Black" ? "#1f2937" : "#f8fafc";
  const mark = side === "Front" ? `<circle cx='60' cy='55' r='10' fill='%2338bdf8'/>` : `<rect x='45' y='40' width='30' height='6' fill='%2394a3b8'/>`;
  const shape = product.name.includes("mug") ? `<rect x='30' y='30' width='50' height='60' rx='6' fill='${fill.replace("#", "%23")}' stroke='%2364748b'/>`
    : `<path d='M30 20 L50 12 L70 12 L90 20 L100 40 L85 45 L85 105 L35 105 L35 45 L20 40 Z' fill='${fill.replace("#", "%23")}' stroke='%2364748b'/>`;
  return `data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='120' height='120' viewBox='0 0 120 120' data-p='${product.id}-${side}'><rect width='120' height='120' fill='%23eef2f7'/>${shape}${mark}</svg>`;
}

function Nav({ data, forceClothes }: { data: Data; forceClothes: boolean }) {
  const account = user(data), cart = cartOf(data);
  const open = data["menu.open"] === true;
  const suggestions = list<{ id: number; name: string }>(data["search.suggestions"]);
  return (
    <nav aria-label="Global navigation" className="border-b border-slate-200 bg-white">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-4 px-4 py-3">
        <button data-testid="UI-menu" type="button" aria-expanded={open} className="rounded border border-slate-300 px-3 py-1.5 text-sm md:hidden">Menu</button>
        <a href="/" aria-label="Logo" className="text-xl font-bold tracking-tight text-slate-800">my<span className="text-sky-600">shop</span></a>
        <div className={`${open ? "flex" : "hidden"} w-full flex-col gap-3 md:flex md:w-auto md:flex-1 md:flex-row md:items-center`}>
          <div className="group relative">
            <a href="/category/clothes" className="block px-2 py-1 text-sm font-semibold uppercase">CLOTHES</a>
            <div className={`${forceClothes ? "flex" : "hidden group-hover:flex group-focus-within:flex"} ${forceClothes ? "" : "md:absolute md:left-0 md:top-full"} z-40 min-w-36 flex-col gap-1 rounded border border-slate-200 bg-white p-2 shadow`}>
              <a href="/category/men" className="px-2 py-1 text-sm hover:bg-slate-50">Men</a>
              <a href="/category/women" className="px-2 py-1 text-sm hover:bg-slate-50">Women</a>
            </div>
          </div>
          <div className="relative md:ml-auto md:w-72">
            <form data-testid="UI-search-form" role="search"><input data-testid="UI-search" type="search" aria-label="Search" placeholder="Search our catalog" autoComplete="off" className={input} /></form>
            {text(data["search.text"]) !== "" && suggestions.length > 0 && data["search.open"] !== false && (
              <div role="region" aria-label="Search suggestions" className="absolute left-0 right-0 top-full z-40 mt-1 rounded border border-slate-200 bg-white p-2 shadow-lg">
                <ul>{suggestions.slice(0, 6).map(item => <li key={item.id}><a href={`/product/${item.id}`} className="block px-2 py-1 text-sm hover:bg-slate-50">{item.name}</a></li>)}</ul>
              </div>
            )}
          </div>
          <select aria-label="Language" defaultValue="en" className="rounded border border-slate-300 px-2 py-1.5 text-sm"><option value="en">English</option><option value="fr">Français</option></select>
          {account ? (
            <div className="flex items-center gap-3 text-sm">
              <span className="text-slate-600">{account.name}</span>
              <a href="/my-account" className={link}>My account</a>
              <button data-testid="UI-sign-out" type="button" className={link}>Sign out</button>
            </div>
          ) : <a href="/login" className="text-sm text-slate-700 hover:text-sky-700">Sign in</a>}
        </div>
        <a href="/cart" aria-label="Cart" className="ml-auto flex items-center gap-1 rounded bg-slate-100 px-3 py-1.5 text-sm md:ml-0"><span aria-hidden="true">🛒</span>Cart <span className="rounded-full bg-sky-600 px-2 text-xs text-white">{cart.count}</span></a>
      </div>
    </nav>
  );
}

export function ProductCard({ product }: { product: Product }) {
  const discounted = product.regularPrice > product.price;
  return (
    <section role="region" aria-label={`Product ${product.name}`} className="group relative rounded border border-slate-200 bg-white p-3">
      <img alt={product.name} src={artwork(product, "Front", product.colors[0])} className="mx-auto h-36 w-36" />
      {discounted && <span className="absolute left-3 top-3 rounded bg-rose-600 px-2 py-0.5 text-xs font-semibold text-white">Sale</span>}
      <h3 className="mt-2 text-sm"><a href={`/product/${product.id}`} className="hover:text-sky-700">{product.name}</a></h3>
      <div className="mt-1 flex items-baseline gap-2">
        <div role="region" aria-label="Sale price" className="font-semibold">{money(product.price)}</div>
        {discounted && <div role="region" aria-label="Regular price" className="text-xs text-slate-400 line-through">{money(product.regularPrice)}</div>}
      </div>
      <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
        <button data-testid="UI-quick-view" data-value={String(product.id)} type="button" className="rounded border border-slate-300 px-2 py-1 hover:bg-slate-50">Quick view</button>
        <a data-testid="UI-card-wishlist" data-value={product.name} href="/my-account/wishlists" className="rounded border border-slate-300 px-2 py-1 hover:bg-slate-50">Wishlist</a>
        {product.colors.map(color => <button key={color} type="button" aria-label={color} title={color} className={`h-5 w-5 rounded-full border border-slate-400 ${color === "Black" ? "bg-slate-800" : "bg-white"}`} />)}
      </div>
    </section>
  );
}

function Modals({ data }: { data: Data }) {
  const quick = (data.quickView ?? null) as Product | null;
  const added = (data.added ?? null) as { name: string; quantity: number; size: string; color: string; price: number } | null;
  const prompt = text(data["signin.prompt"]);
  const overlay = "fixed inset-0 z-50 flex items-center justify-center bg-black/40";
  return (
    <>
      {quick && (
        <div className={overlay}>
          <div role="dialog" aria-modal="true" aria-label={`Quick view ${quick.name}`} className="flex w-[36rem] gap-4 rounded bg-white p-6 shadow-xl">
            <img alt="" src={artwork(quick, "Front", quick.colors[0])} className="h-40 w-40" />
            <div className="flex-1">
              <h2 className="text-lg font-semibold">{quick.name}</h2>
              <div role="region" aria-label="Sale price" className="mt-2 text-xl">{money(quick.price)}</div>
              <p className="mt-2 text-sm text-slate-600">{quick.description}</p>
              <button data-testid="UI-quick-close" type="button" className={`${secondary} mt-4`}>Close</button>
            </div>
          </div>
        </div>
      )}
      {added && (
        <div className={overlay}>
          <div role="dialog" aria-modal="true" aria-label="Product successfully added to your shopping cart" className="w-[32rem] rounded bg-white p-6 shadow-xl">
            <p className="font-semibold text-emerald-700">✔ Product successfully added to your shopping cart</p>
            <p className="mt-3">{added.name}</p>
            <p className="text-sm text-slate-600">Size: {added.size} · Color: {added.color} · Quantity: {added.quantity}</p>
            <div className="mt-4 flex justify-end gap-2">
              <button data-testid="UI-added-continue" type="button" className={secondary}>Continue shopping</button>
              <button data-testid="UI-added-checkout" type="button" className={primary}>Proceed to checkout</button>
            </div>
          </div>
        </div>
      )}
      {prompt && (
        <div className={overlay}>
          <div role="dialog" aria-modal="true" aria-label="Sign in required" className="w-96 rounded bg-white p-6 shadow-xl">
            <h2 className="font-semibold">Sign in required</h2>
            <p className="mt-2 text-sm">You need to be signed in to save {prompt}.</p>
            <div className="mt-4 flex justify-end gap-2">
              <button data-testid="UI-prompt-close" type="button" className={secondary}>Cancel</button>
              <a href="/login" className={primary}>Go to sign in</a>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

export function Layout({ data, page, forceClothes = false, children }: { data: Data; page: string; forceClothes?: boolean; children: ReactNode }) {
  return (
    <div data-testid={`UI-${page}-page`} className="min-h-screen bg-slate-50 font-sans text-slate-800">
      <Nav data={data} forceClothes={forceClothes} />
      <main className="mx-auto max-w-7xl px-4 py-6">{children}</main>
      <footer className="mt-10 border-t border-slate-200 bg-white">
        <div className="mx-auto grid max-w-7xl grid-cols-3 gap-6 px-4 py-8 text-sm text-slate-600">
          <div><h2 className="mb-2 font-semibold text-slate-800">Products</h2><p>Prices drop · New products · Best sales</p></div>
          <div><h2 className="mb-2 font-semibold text-slate-800">Our company</h2><p>Delivery · Legal notice · Terms and conditions of use</p></div>
          <div><h2 className="mb-2 font-semibold text-slate-800">Store information</h2><p>1 Commerce Road, Shanghai</p></div>
        </div>
      </footer>
      <Modals data={data} />
    </div>
  );
}

export function Money({ name, value, className = "" }: { name: string; value: number; className?: string }) {
  return <div role="region" aria-label={name} className={className}>{money(value)}</div>;
}
