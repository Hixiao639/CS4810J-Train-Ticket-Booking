import { useEffect, useState } from "react";
import type { UiPageProps } from "./ui-runtime";
import { artwork, input, Layout, link, list, money, Money, primary, ProductCard, secondary, text, type Data, type Product } from "./layout";

const SLIDES = [
  { name: "Summer collection promotion", color: "%230ea5e9", caption: "Summer collection — up to 20% off" },
  { name: "New arrivals promotion", color: "%23f97316", caption: "New arrivals in CLOTHES" },
];

// Slide rotation is presentation-local: it advances on a timer and on Next.
function Carousel({ detailId }: { detailId: number }) {
  const [index, setIndex] = useState(0);
  useEffect(() => { const timer = setInterval(() => setIndex(value => (value + 1) % SLIDES.length), 3000); return () => clearInterval(timer); }, []);
  const slide = SLIDES[index];
  return (
    <section role="region" aria-label="Carousel" className="relative overflow-hidden rounded bg-white">
      <img alt={slide.name} aria-label={slide.name} src={`data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='1200' height='300' data-s='${index}'><rect width='1200' height='300' fill='${slide.color}'/></svg>`} className="h-56 w-full object-cover" />
      <div className="absolute inset-0 flex flex-col items-start justify-center gap-3 p-10 text-white">
        <p className="text-2xl font-bold">{slide.caption}</p>
        <a href={`/product/${detailId}`} className="rounded bg-white px-4 py-2 text-sm font-semibold text-slate-800">Shop now</a>
      </div>
      <button type="button" onClick={() => setIndex(value => (value + SLIDES.length - 1) % SLIDES.length)} className="absolute bottom-2 right-24 rounded-full bg-white/80 px-3 py-1">Previous</button>
      <button type="button" onClick={() => setIndex(value => (value + 1) % SLIDES.length)} className="absolute bottom-2 right-2 rounded-full bg-white/80 px-3 py-1">Next</button>
    </section>
  );
}

export function HomePage({ data }: UiPageProps) {
  const products = list<Product>(data.products);
  const detail = products.find(product => product.name === "Hummingbird detail t-shirt");
  return (
    <Layout data={data} page="home">
      <Carousel detailId={detail?.id ?? 1} />
      <section role="region" aria-label="Popular Products" className="mt-8">
        <h2 className="mb-4 text-center text-xl font-semibold uppercase">Popular Products</h2>
        <div className="grid grid-cols-2 gap-4 md:grid-cols-4">{products.filter(product => product.popular).map(product => <ProductCard key={product.id} product={product} />)}</div>
      </section>
      <section role="region" aria-label="Promotions" className="mt-8 grid grid-cols-2 gap-4">
        <div className="rounded bg-amber-100 p-6"><h2 className="font-semibold">Free shipping over $100</h2><p className="text-sm">On all CLOTHES orders this month.</p></div>
        <div className="rounded bg-sky-100 p-6"><h2 className="font-semibold">Hummingbird week</h2><p className="text-sm">Selected Hummingbird t-shirts are on sale.</p></div>
      </section>
      <section role="region" aria-label="Newsletter" className="mt-8 flex items-center gap-4 rounded bg-white p-6">
        <p className="flex-1 text-sm">Get our latest news and special sales.</p>
        <input aria-label="Your email address" placeholder="Your email address" className={`${input} w-64`} />
        <button type="button" className={primary}>Subscribe</button>
      </section>
    </Layout>
  );
}

const CATEGORY: Record<string, { name: string; description: string }> = {
  clothes: { name: "CLOTHES", description: "Discover our favorites fashionable discoveries, a selection of cool items to integrate in your wardrobe." },
  men: { name: "Men", description: "T-shirts, sweaters, hoodies and Men's accessories. From basics to original creations, for every style." },
  women: { name: "Women", description: "T-shirts, sweaters, hoodies and Women's accessories. From basics to original creations, for every style." },
};
const SORTS: [string, string][] = [["relevance", "Relevance"], ["name", "Name, A to Z"], ["price-asc", "Price, low to high"], ["price-desc", "Price, high to low"]];
const FACETS: [string, string, string[]][] = [["size", "Size", ["S", "M", "L", "XL"]], ["color", "Color", ["White", "Black"]], ["composition", "Composition", ["Cotton", "Ceramic", "Polyester"]], ["brand", "Brand", ["Hummingbird", "Studio Basics"]]];
const PAGE_SIZE = 12;

export function applyFilters(products: Product[], data: Data) {
  const selected = (key: string) => list<string>(data[`filter.${key}`]);
  const minimum = Number(text(data["filter.min"]));
  let result = products.filter(product =>
    (data["filter.inStock"] !== true || product.inStock) && (data["filter.onSale"] !== true || product.regularPrice > product.price)
    && (!selected("size").length || selected("size").some(size => product.sizes.includes(size)))
    && (!selected("color").length || selected("color").some(color => product.colors.includes(color)))
    && (!selected("composition").length || selected("composition").includes(product.composition))
    && (!selected("brand").length || selected("brand").includes(product.brand))
    && (!text(data["filter.min"]) || Number.isNaN(minimum) || product.price >= minimum));
  const sort = text(data.sort) || "relevance";
  if (sort === "name") result = [...result].sort((a, b) => a.name.localeCompare(b.name));
  if (sort === "price-asc") result = [...result].sort((a, b) => a.price - b.price || a.position - b.position);
  if (sort === "price-desc") result = [...result].sort((a, b) => b.price - a.price || a.position - b.position);
  return result;
}

function Listing({ data, products }: { data: Data; products: Product[] }) {
  const filtered = applyFilters(products, data);
  const pages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const page = Math.min(Math.max(1, Number(data["listing.page"]) || 1), pages);
  const shown = filtered.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE);
  const start = filtered.length ? (page - 1) * PAGE_SIZE + 1 : 0, end = (page - 1) * PAGE_SIZE + shown.length;
  return (
    <div className="flex gap-6">
      <section key={text(data["filter.session"])} role="region" aria-label="Filters" className="w-56 shrink-0 space-y-4 rounded bg-white p-4 text-sm">
        <div className="flex items-center justify-between"><h2 className="font-semibold">Filter By</h2><button data-testid="UI-filter-clear" type="button" className={link}>Clear all</button></div>
        <fieldset><legend className="mb-1 font-semibold">Availability</legend>
          <label className="flex items-center gap-2"><input data-testid="UI-filter" data-item="inStock" type="checkbox" defaultChecked={data["filter.inStock"] === true} />In stock</label></fieldset>
        <fieldset><legend className="mb-1 font-semibold">Selections</legend>
          <label className="flex items-center gap-2"><input data-testid="UI-filter" data-item="onSale" type="checkbox" defaultChecked={data["filter.onSale"] === true} />On sale</label></fieldset>
        {FACETS.map(([key, name, values]) => (
          <fieldset key={key}><legend className="mb-1 font-semibold">{name}</legend>
            {values.map(value => <label key={value} className="flex items-center gap-2"><input data-testid="UI-filter" data-item={`${key}:${value}`} type="checkbox" defaultChecked={list<string>(data[`filter.${key}`]).includes(value)} />{value}</label>)}
          </fieldset>
        ))}
        <div><label htmlFor="filter-min" className="mb-1 block font-semibold">Minimum price</label><input id="filter-min" data-testid="UI-filter-min" type="number" min={0} className={input} /></div>
      </section>
      <div className="min-w-0 flex-1">
        <div className="flex items-center justify-between rounded bg-white p-3 text-sm">
          <div role="status" aria-label="Product count">{`Showing ${start}-${end} of ${filtered.length} item(s)`}</div>
          <label className="flex items-center gap-2">Sort by:
            <select data-testid="UI-sort" aria-label="Sort by" defaultValue={text(data.sort) || "relevance"} className="rounded border border-slate-300 px-2 py-1">{SORTS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select>
          </label>
        </div>
        <section role="region" aria-label="Product list" className="mt-4 grid grid-cols-2 gap-4 lg:grid-cols-3">{shown.map(product => <ProductCard key={product.id} product={product} />)}</section>
        <nav aria-label="Pagination" className="mt-4 flex items-center justify-end gap-2 text-sm">
          <button data-testid="UI-page" data-value={String(page - 1)} type="button" disabled={page <= 1} className={`${secondary} disabled:opacity-40`}>Previous</button>
          {Array.from({ length: pages }, (_, index) => <button key={index} data-testid="UI-page" data-value={String(index + 1)} type="button" aria-current={index + 1 === page ? "page" : undefined} aria-label={`Page ${index + 1}`} className={index + 1 === page ? "font-bold" : ""}>{index + 1}</button>)}
          <button data-testid="UI-page" data-value={String(page + 1)} type="button" disabled={page >= pages} className={`${secondary} disabled:opacity-40`}>Next</button>
        </nav>
      </div>
    </div>
  );
}

export function CategoryPage({ data }: UiPageProps) {
  const slug = text(data.slug) || "men";
  const category = CATEGORY[slug] ?? CATEGORY.men;
  const products = list<Product>(data.products).filter(product => slug === "clothes" || product.category === slug);
  return (
    <Layout data={data} page="category" forceClothes={slug === "clothes"}>
      <nav aria-label="Breadcrumb" className="mb-3 text-sm text-slate-500">
        <a href="/" className={link}>Home</a> <span aria-hidden="true">/</span> {slug === "clothes" ? <span>CLOTHES</span> : <><a href="/category/clothes" className={link}>CLOTHES</a> <span aria-hidden="true">/</span> <span>{category.name}</span></>}
      </nav>
      <div className="mb-4 rounded bg-white p-4">
        <h1 className="text-2xl font-semibold">{category.name}</h1>
        <section role="region" aria-label="Category description" className="mt-2 text-sm text-slate-600">{category.description}</section>
        {slug === "clothes" && (
          <section role="region" aria-label="Subcategories" className="mt-4 flex gap-3">
            <a href="/category/men" className={secondary}>Men</a><a href="/category/women" className={secondary}>Women</a>
          </section>
        )}
      </div>
      <Listing data={data} products={products} />
    </Layout>
  );
}

export function SearchPage({ data }: UiPageProps) {
  const results = list<Product>(data["search.results"]);
  return (
    <Layout data={data} page="search">
      <h1 className="mb-4 text-2xl font-semibold">Search results</h1>
      <p className="mb-4 text-sm text-slate-600">{results.length} result(s) for “{text(data.q)}”</p>
      <section role="region" aria-label="Product list" className="grid grid-cols-2 gap-4 lg:grid-cols-4">{results.map(product => <ProductCard key={product.id} product={product} />)}</section>
    </Layout>
  );
}

type Detail = Product & { reviews: { author: string; title: string; body: string; rating: number }[]; averageRating: number | null; related: { id: number; name: string }[] };

export function ProductPage({ data }: UiPageProps) {
  const product = (data.product ?? null) as Detail | null;
  if (!product) return <Layout data={data} page="product"><p>Loading…</p></Layout>;
  const size = text(data["sel.size"]) || product.combinations[0].size, color = text(data["sel.color"]) || product.combinations[0].color;
  const combo = product.combinations.find(item => item.size === size && item.color === color);
  const price = combo?.price ?? product.price, regular = combo?.regularPrice ?? product.regularPrice;
  const side = text(data["sel.image"]) === "Back" ? "Back" : "Front";
  const tab = text(data["product.tab"]) || "Description";
  const recent = list<{ id: number; name: string }>(data.recent);
  const quantity = Number(text(data["sel.quantity"]) || "1");
  return (
    <Layout data={data} page="product">
      <nav aria-label="Breadcrumb" className="mb-3 text-sm text-slate-500"><a href="/" className={link}>Home</a> / <a href="/category/clothes" className={link}>CLOTHES</a> / <a href={`/category/${product.category}`} className={link}>{product.category === "men" ? "Men" : "Women"}</a></nav>
      <div className="grid grid-cols-2 gap-8 rounded bg-white p-6">
        <section role="region" aria-label="Product images">
          <img alt={product.name} src={artwork(product, side, color)} className="mx-auto h-80 w-80" />
          <div className="mt-3 flex items-center gap-2">
            {(["Front", "Back"] as const).map(name => <button key={name} data-testid="UI-thumbnail" data-value={name} type="button" aria-label={name} aria-pressed={side === name} className={`rounded border p-1 ${side === name ? "border-sky-600" : "border-slate-200"}`}><img alt="" src={artwork(product, name, color)} className="h-14 w-14" /></button>)}
            <button data-testid="UI-zoom" type="button" className={`${secondary} ml-auto`}>Zoom</button>
          </div>
        </section>
        <div>
          <h1 className="text-2xl font-semibold">{product.name}</h1>
          <section role="region" aria-label="Product information" className="mt-3 space-y-3">
            <p className="hidden">{product.name}</p>
            <div className="flex items-baseline gap-3">
              <Money name="Sale price" value={price} className="text-2xl font-semibold" />
              {regular > price && <><Money name="Regular price" value={regular} className="text-slate-400 line-through" /><span className="rounded bg-rose-600 px-2 py-0.5 text-xs text-white">Save {Math.round((1 - price / regular) * 100)}%</span></>}
            </div>
            <p className="text-xs text-slate-500">Tax included. Tax excluded: {money(price / 1.2)}</p>
            <p className="text-sm">{product.description}</p>
            <div role="status" aria-label="Stock" className="text-sm">{combo ? `Available stock: ${combo.stock}` : "This combination is not available"}</div>
            <div className="flex items-center gap-4 text-sm">
              <label className="flex items-center gap-2">Size <select data-testid="UI-sel-size" aria-label="Size" defaultValue={size} className="rounded border border-slate-300 px-2 py-1">{product.sizes.map(value => <option key={value} value={value}>{value}</option>)}</select></label>
              <fieldset className="flex items-center gap-2"><legend className="sr-only">Color</legend>
                {product.colors.map(value => <label key={value} className="flex items-center gap-1"><input data-testid="UI-sel-color" type="radio" name="color" value={value} defaultChecked={value === color} />{value}</label>)}</fieldset>
            </div>
            <div className="flex items-center gap-2">
              <button data-testid="UI-qty-dec" type="button" aria-label="Decrease quantity" disabled={quantity <= 1} className={`${secondary} disabled:opacity-40`}>−</button>
              <input data-testid="UI-sel-quantity" type="number" min={1} aria-label="Quantity" className="w-16 rounded border border-slate-300 px-2 py-1.5 text-center" />
              <button data-testid="UI-qty-inc" type="button" aria-label="Increase quantity" className={secondary}>+</button>
              <button data-testid="UI-add-to-cart" type="button" className={primary}>Add to cart</button>
              <a data-testid="UI-product-wishlist" data-value={product.name} href="/my-account/wishlists" className={link}>Wishlist</a>
            </div>
            {text(data["product.error"]) && <p role="alert" className="rounded bg-rose-50 px-3 py-2 text-sm text-rose-700">{text(data["product.error"])}</p>}
          </section>
        </div>
      </div>
      <div className="mt-6 rounded bg-white p-6">
        <div role="tablist" className="flex gap-4 border-b border-slate-200">
          {["Description", "Product Details"].map(name => <button key={name} id={`tab-${name.replace(" ", "-")}`} data-testid="UI-product-tab" data-value={name} type="button" role="tab" aria-selected={tab === name} aria-controls={`panel-${name.replace(" ", "-")}`} className={`px-3 py-2 text-sm ${tab === name ? "border-b-2 border-sky-600 font-semibold" : ""}`}>{name}</button>)}
        </div>
        {tab === "Description"
          ? <div id="panel-Description" role="tabpanel" aria-labelledby="tab-Description" className="py-4 text-sm">{product.description}</div>
          : <div id="panel-Product-Details" role="tabpanel" aria-labelledby="tab-Product-Details" className="space-y-1 py-4 text-sm">
              <p>Reference: {product.reference}</p><p>Brand: {product.brand}</p><h3 className="font-semibold">Data sheet</h3><p>Composition: {product.composition.toLowerCase()}</p><p>Features: {product.features}</p></div>}
      </div>
      <section role="region" aria-label="Reviews" className="mt-6 rounded bg-white p-6 text-sm">
        <h2 className="font-semibold">Reviews</h2>
        <p className="mt-1">Average rating: {product.averageRating ?? "No ratings yet"}</p>
        <ul className="mt-2 space-y-2">{product.reviews.map((review, index) => <li key={index}><strong>{review.title}</strong> — {review.body} <span className="text-slate-500">({review.rating}/5, {review.author})</span></li>)}</ul>
        <button data-testid="UI-write-review" data-value={product.name} type="button" className={`${secondary} mt-3`}>Write your review</button>
      </section>
      <div className="mt-6 grid grid-cols-2 gap-6">
        <section role="region" aria-label="Recently viewed" className="rounded bg-white p-6 text-sm"><h2 className="mb-2 font-semibold">Recently viewed</h2>
          <ul>{recent.map(item => <li key={item.id}><a href={`/product/${item.id}`} className={link}>{item.name}</a></li>)}</ul></section>
        <section role="region" aria-label="Related products" className="rounded bg-white p-6 text-sm"><h2 className="mb-2 font-semibold">Related products</h2>
          <ul>{product.related.map(item => <li key={item.id}><a href={`/product/${item.id}`} className={link}>{item.name}</a></li>)}</ul></section>
      </div>
      {data["product.zoom"] === true && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60">
          <div role="dialog" aria-modal="true" aria-label="Product image" className="rounded bg-white p-4">
            <img alt={product.name} src={artwork(product, side, color)} className="h-[28rem] w-[28rem]" />
            <button data-testid="UI-zoom-close" type="button" className={`${secondary} mt-2`}>Close</button>
          </div>
        </div>
      )}
    </Layout>
  );
}
