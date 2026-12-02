# Blueprint: prestashop

match: PrestaShop B2C storefront

## Shared context

A PrestaShop-like clothing store: catalog with filters, product detail with combinations, cart, multi-step checkout, customer accounts with addresses, order history and wishlists.

### Data model (`backend/src/schema.sql`)

- `Customer(id PK, email UNIQUE, password_hash, first_name, last_name, title DEFAULT '', birthdate DEFAULT '', newsletter 0/1, offers 0/1)`
- `Session(token PK, user_id → Customer CASCADE, remember 0/1)`
- `Product(id PK, name UNIQUE, category 'men'|'women', brand, composition, reference, description, features, position, popular 0/1)`
- `Combination(id PK AUTOINCREMENT, product_id, size, color, price REAL, regular_price REAL, stock INTEGER)` — the lowest id per product is its default combination.
- `Review(id PK, product_id, author, title, body, rating)`
- `Cart(token PK)`, `CartItem(id PK, cart → Cart CASCADE, combination_id, quantity)`
- `Address(id PK, customer_id → Customer CASCADE, alias, first_name, last_name, address, postal_code, city, country, phone, UNIQUE(customer_id, alias))`
- `Orders(reference PK, customer_id, placed_at, status, carrier, payment, shipping REAL, total REAL, address TEXT, invoice_address TEXT)`, `OrderItem(id PK, reference → Orders CASCADE, combination_id, name, size, color, price REAL, quantity)`
- `Wishlist(id PK, customer_id → Customer CASCADE, name)`, `WishlistItem(wishlist_id → Wishlist CASCADE, product_id, PK(wishlist_id, product_id))`

### Seed (skip when any Customer exists)

- Customers: email `prestashop_<key>@example.com`, password `ShopPass123!`, first name `Store`, last name `User`, title `Mr.`, keys: `user, checkout_user, checkout_address_user, checkout_new_address_user, checkout_invoice_user, checkout_6_6_user, checkout_6_7_user, profile_user, address_view_user, address_create_user, address_edit_user, address_delete_user, order_history_user, wishlist_view_user, wishlist_create_user, wishlist_rename_user, wishlist_delete_user, wishlist_remove_user, wishlist_cart_user`.
- Men products, id = position+1 in this order. Columns: name, price, regular price, stock, brand, composition, colors, sizes, popular:
  1. `Hummingbird detail t-shirt` — special combinations (M, White, 24, 30, stock 50) then (L, Black, 36, 45, stock 2); brand Hummingbird, Cotton, popular.
  2. `Hummingbird cart t-shirt` 25/25/40 Hummingbird Cotton [White,Black] [S,M,L,XL] popular
  3. `Hummingbird checkout-step t-shirt` 26/26/40 Hummingbird Cotton same colors/sizes popular
  4. `Hummingbird order-confirmation t-shirt` 27/27/40 popular
  5. `Hummingbird order-complete t-shirt` 28/28/40
  6. `Hummingbird order-history t-shirt` 29/29/40
  7. `Hummingbird wishlist t-shirt` 30/30/40
  8. `White t-shirt` 22/22/30 Studio Basics Cotton [White] [S,M,L] popular
  9. `Black mug` 12/12/0 Studio Basics Ceramic [Black] [One size]
  10–13. `Catalog item 1..4` 15/16/17/18, stock 20, Studio Basics Polyester [Black] [S,L]
  For products 2–13 insert one combination per color × size with the listed price/regular/stock, sizes ordered so that `M` comes first (so the default combination is M/first color).
- Detail t-shirt: reference `HB-DETAIL`; all t-shirts/catalog items: description `Regular fit, round neckline, short sleeves. Made of extra long staple pima cotton.`, features `Regular fit`; mug: description `A sturdy ceramic mug for morning coffee.`, features `Dishwasher safe`; other references `PS-<3-digit id>`.
- Women products: `Floral summer blouse` (32) and `Linen wrap skirt` (38), one M/White combination each, stock 10.
- Review on the detail t-shirt: author Alex, title `Good fit`, body `Good fit and soft fabric; true to size.`, rating 4.
- Order `PS-HISTORY-001` for order_history_user: placed `2026-07-18T10:00:00.000Z`, status `Delivered`, carrier `Delivery`, payment `Bank wire`, shipping 5, total 34, address and invoice `Store User\n1 Commerce Road\n200000 Shanghai\nChina\n13800000020`; one item: the order-history t-shirt default combination, price 29, quantity 1.
- Wishlist `Favorites` containing `Hummingbird wishlist t-shirt` for wishlist_view_user, wishlist_remove_user and wishlist_cart_user.

### Business rules

- Cart belongs to the browser: cookie `ps_cart=<token>` created on first add; independent of login. `cart` summary: items (id, quantity, combinationId, size, color, price, regularPrice, productId, name, subtotal), count = sum of quantities, subtotal, discount = Σ (regular − price) × qty, shipping = 5 when non-empty else 0, total = subtotal + shipping.
- Adding more than the combination's stock (including what is already in the cart) → 409 `There are not enough products in stock for this quantity.`; nothing added.
- Address alias is unique per customer: creating an address whose alias exists replaces that address's fields.
- Creating a wishlist whose name already exists for the customer returns the existing one.
- Placing an order requires a session, accepted terms, payment `Bank wire` or `Pay by Check`, a non-empty cart and an own delivery address; it records items, decrements stock, empties the cart. Reference `PS-` + 8 random hex uppercase. placed_at `2026-10-06T12:00:00.000Z`. Status `Awaiting bank wire payment`.
- Login 401 `Authentication failed.`. Registration requires first/last name, email, password (≥5) and `terms: true`; duplicate email 409; creates and logs in. Information update requires the current password (403 `Invalid current password.`); may change email and/or set a new password.

### API contract

`GET/POST/DELETE /api/session` (POST `{ email, password, remember }` → `{ user: { id, email, firstName, lastName, name } }`), `POST /api/customers`, `PUT /api/customers/me` `{ email, currentPassword, newPassword }` → `{ user }`, `POST /api/password-reset` `{ email }` → `{ message: "If this email address has been registered in our shop, a password reset link has been sent by email to <email>." }`,
`GET /api/products` → `{ products }` (Product shape: id, name, category, brand, composition, reference, description, features, position, popular, price & regularPrice of the default combination, inStock (any combination stock>0), sizes, colors, combinations[]), `GET /api/products/:id` → `{ product: {...Product, reviews, averageRating, related: {id,name}[] (same category, other products, max 6)} }`, `GET /api/search?q=` → `{ products }` (all terms in name+description),
`GET /api/cart`, `POST /api/cart/items` `{ combinationId | productId, quantity }` → 201 `{ cart }`, `PATCH /api/cart/items/:id` `{ quantity }`, `DELETE /api/cart/items/:id`,
`GET/POST /api/addresses`, `PUT/DELETE /api/addresses/:id` (fields alias, firstName, lastName, address, postalCode, city, country, phone; all required),
`GET /api/orders`, `POST /api/orders` `{ addressId, invoiceAddressId?, payment, terms }` → 201 `{ order }`, `GET /api/orders/:reference`, `POST /api/orders/:reference/reorder` → `{ cart }`, `GET /api/orders/:reference/invoice` → `application/pdf` with `Content-Disposition: attachment; filename="invoice-<reference>.pdf"` (a minimal valid one-page PDF built by hand, starting with `%PDF-1.4`),
`GET/POST /api/wishlists`, `GET/PUT/DELETE /api/wishlists/:id`, `DELETE /api/wishlists/:id/products/:productId`.
All customer endpoints return 401 without a session and only touch the customer's own rows.

### Accessibility contract (exact)

Global navigation on every page: `<nav aria-label="Global navigation">` containing, in DOM order: button `Menu` (only visible below the `md` breakpoint; toggles the menu block), link `Logo` (`aria-label="Logo"`, → `/`), and a menu block (hidden below md unless Menu is open; always visible at md+) holding: link `CLOTHES` (→ `/category/clothes`) with a dropdown of links `Men` (→ `/category/men`) and `Women` (→ `/category/women`) shown on hover and on keyboard focus within (CSS `group-hover`/`group-focus-within`) and always shown on the CLOTHES page; a `<form role="search">` with `<input type="search" aria-label="Search">`; `<select aria-label="Language">` (English, Français); when logged out link `Sign in` (→ `/login`, must be a LINK, not a button); when logged in the text `{first} {last}`, link `My account` (→ `/my-account`) and button `Sign out`; then link `Cart` (`aria-label="Cart"`, → `/cart`) whose text includes the cart count. Typing in Search shows region `Search suggestions` listing matching product names (text); Enter → `/search/<q>`.
Every page has a `<footer>`.

Product card (listing, search, popular): `<section role="region" aria-label={"Product " + name}>` with `<img alt={name}>`, a `Sale` badge when discounted, a link with exactly the name (→ `/product/:id`), `<div role="region" aria-label="Sale price">$24.00</div>` and, when discounted, `<div role="region" aria-label="Regular price">$30.00</div>`; buttons/links `Quick view` (button), `Wishlist` (link), and one color swatch button per color named by the color (e.g. `White`). Money regions contain exactly one number.

Modals (rendered by the layout, fixed overlay): `role="dialog" aria-label={"Quick view " + name}` with the name, a `Sale price` region and button `Close`; `role="dialog" aria-label="Product successfully added to your shopping cart"` with the product name, size/color/quantity and buttons `Continue shopping` (closes) and `Proceed to checkout` (→ `/cart`); `role="dialog" aria-label="Sign in required"` mentioning the product name with button `Cancel` and link `Go to sign in`.

Pages:
| Route | Content |
| --- | --- |
| `/` | Region `Carousel` (one visible `<img>` whose `alt` and `aria-label` name the current slide, e.g. "Summer collection promotion" / "New arrivals promotion"; auto-advances every 3 s; buttons `Previous` and `Next` placed at the bottom so they do not overlap; a link `Shop now` → detail t-shirt); region `Popular Products` with h2 `Popular Products` and cards of popular products; region `Promotions`; region `Newsletter`. |
| `/category/:slug` | (`clothes`, `men`, `women`) `<nav aria-label="Breadcrumb">` `Home / CLOTHES / Men` (CLOTHES is a link except on the clothes page); h1 category name (`CLOTHES`, `Men`, `Women`); region `Category description` (text includes the category name); on clothes a region `Subcategories` with links `Men`, `Women`; then the listing. Clothes lists all products. |
| `/search/:q` | h1 "Search results"; region `Product list` with cards. |
| `/product/:id` | Detail (below). |
| `/cart` | Cart (below). |
| `/checkout` | Checkout (below). |
| `/order-confirmation/:reference` | h1 `Order confirmation`; region `Order reference` ("Order reference: …"); order details block; button `Continue shopping` → `/`. |
| `/login` | `<label>` Email, Password (with button `SHOW`/`HIDE` toggling type), checkbox `Remember me`, submit button `Sign in`; links `Forgot your password?` (→ `/password-recovery`) and `No account? Create one here` (→ `/registration`). Success → `/my-account`. |
| `/registration` | Radios `Mr.`/`Mrs.`; `<label>` inputs `First name`, `Last name`, `Email`, `Password`, `Birthdate`; checkboxes with `aria-label` `Receive offers`, `Newsletter`, `Terms`; button `Save` → register → `/`. |
| `/password-recovery` | `<label>` Email; button `Send`; then `role="status" aria-label="Password reset confirmation"` with the message. |
| `/my-account` | h1 `My account`; region `Account overview` with "Welcome back, Store User" and links `Information`, `Addresses`, `Order history and details`, `Wishlist`. |
| `/my-account/information` | `<label>` `Email` (prefilled once loaded), `Current password`, `New password`; button `Save`; success `role="status" aria-label="Profile update"` "Information successfully updated." (email field shows the new value); error `role="alert"`. |
| `/my-account/addresses` | One `<article aria-label={alias}>` per address with alias heading, `First Last`, address, `postal city`, country, phone, buttons `Update` (→ edit form) and `Delete` (`window.confirm`, then delete and reload); button `Create new address`. |
| `/my-account/addresses/new`, `/my-account/addresses/:id/edit` | Address form (below) with button `Save` → `/my-account/addresses`. |
| `/my-account/orders` | Region `Order history` with a `<table>`; each order row is `<tr aria-label={reference}>` with reference, product names, date (YYYY-MM-DD), `<div role="region" aria-label="Total">`, status, link `PDF` (`<a href="/api/orders/REF/invoice" download="invoice-REF.pdf">`), link `Details` (→ `/my-account/orders/REF`) and link `Reorder` (reorder → `/cart`). |
| `/my-account/orders/:reference` | Order details block. |
| `/my-account/wishlists` | button `Create new wishlist` opening dialog `Create new wishlist` (`<label>` `Name`, buttons `Cancel`, `Save`); one `<li aria-label={name}>` per wishlist with a link named the wishlist (→ `/my-account/wishlists/:id`), count, buttons `Edit` (dialog `Rename wishlist` with `Name` prefilled and `Save`) and `Delete` (`window.confirm`). |
| `/my-account/wishlists/:id` | h1 wishlist name; one `<li aria-label={product name}>` per product with a product link, price, buttons `Add to cart` (adds default combination, shows the added dialog) and `Remove` (`window.confirm`). |

Order details block: `<section role="region" aria-label="Order details">` listing items as `{name} ({size}, {color}) — Quantity: {q} — $x`, `Shipping method: {carrier}`, `Payment method: {payment}`, the delivery address lines, and `<div role="region" aria-label="Total">`.

Listing (category pages): left `<section role="region" aria-label="Filters">` with button `Clear all`, checkboxes `In stock`, `On sale`, size checkboxes `S, M, L, XL`, color checkboxes `White, Black`, composition `Cotton, Ceramic, Polyester`, brand `Hummingbird, Studio Basics`, and `<label>` `Minimum price` number input (applied as typed; empty = no minimum). Filters combine by intersection; facet values within a group are OR. Right: `<div role="status" aria-label="Product count">Showing {start}-{end} of {total} item(s)</div>`, `<label>`ed select `Sort by` (Relevance, Name A to Z, `Price, low to high`, Price high to low), `<section role="region" aria-label="Product list">` with the page's cards (12 per page, catalog order = position), and `<nav aria-label="Pagination">` with buttons `Previous`, page numbers (aria-label `Page n`) and `Next` (disabled at the ends). Any filter change returns to page 1. `Clear all` resets every filter including the minimum price input (to empty).

Product detail: breadcrumb; `<section role="region" aria-label="Product images">` with exactly one named `<img alt={name}>` (the main image, `src` differs per side Front/Back and color), thumbnail buttons `Front` and `Back` (their inner images use `alt=""`) and button `Zoom` (opens `role="dialog" aria-label="Product image"` with `<img alt={name}>` of the current side and button `Close`); `<section role="region" aria-label="Product information">` containing `<h1>{name}</h1>`, `Sale price` and (when discounted) `Regular price` regions for the SELECTED combination, a badge `Save 20%`, text "Tax included. Tax excluded: $20.00", the description, `<div role="status" aria-label="Stock">Available stock: {n}</div>`, `<label>`ed select `Size`, color radios (`<label><input type="radio" name="color">White</label>`), button `Decrease quantity` (disabled at 1), number input `aria-label="Quantity"` (default 1), button `Increase quantity`, button `Add to cart`, link `Wishlist`, and errors in `role="alert"`. Tabs `Description` / `Product Details` (`role="tab"` + `role="tabpanel"` with `aria-labelledby` the tab id; ids must not contain spaces); Product Details panel: `Reference: HB-DETAIL`, `Brand`, h3 `Data sheet`, `Composition: cotton` (lowercase), `Features: Regular fit`. Region `Reviews`: "Average rating: 4", review titles/bodies, button `Write your review`. Region `Recently viewed` (product names visited in this browser session, most recent first, including the current product, as links) and region `Related products` (links). Wishlist link and Write your review: when logged out open the Sign in required dialog; Wishlist when logged in → `/my-account/wishlists`.

Cart page: h1 `Shopping cart`; when empty the text "Your cart is empty."; else a table with one `<tr aria-label={product name}>` per item: `<img alt={name}>`, name, `Size: M`, `Color: White`, `<div role="region" aria-label="Unit price">`, buttons `Decrease quantity` / `Increase quantity`, `<input type="number" aria-label="Quantity">` (on change/blur: PATCH; keyed by quantity so it resets after reloads), `<div role="region" aria-label="Subtotal">`, button `Delete` (DELETE `/api/cart/items/:id` returns `{ cart }`). Link `Continue shopping` → `/category/men`. Aside `<section role="region" aria-label="Cart summary">` with `<div role="region" aria-label="Items subtotal">`, `Shipping`, `Discount` (only when > 0), `Total`, text "Taxes included in all prices.", button `Proceed to checkout` (→ `/checkout`).

Checkout page (`/checkout`), all sections stacked, Order summary aside (`<section role="region" aria-label="Order summary">` listing `q × name`, regions `Subtotal`, `Shipping`, `Total` from the cart):
1. `<section role="region" aria-label="Personal Information">`: logged in → "Connected as {name} ({email})." (plus button `Continue` → step 2 when `step === 'personal'`); logged out → link to sign in and button `Continue` (→ step 2).
2. `<section role="region" aria-label="Addresses">`: when it is the current step: one row per address with radio (`aria-label={alias}`, name group `co-address`), address lines, button `Edit address {alias}`; button `Add new address`; checkbox `aria-label="Use same address"` (checked by default); button `Continue` (requires a selected address). When unchecked, a separate `<section role="region" aria-label="Invoice address">` lists the addresses (alias + street) as radios. Add/Edit shows the address form inline with `Save` and `Cancel`. When the step is completed: only a summary line and button `Edit Addresses` (no radios rendered).
3. `<section role="region" aria-label="Shipping Method">`: current step → radio `Delivery` with `<div role="region" aria-label="Shipping cost">$5.00</div>` and button `Continue`; completed → summary + button `Edit Shipping Method` (reopening keeps Delivery checked).
4. `<section role="region" aria-label="Payment">`: radios `Bank wire`, `Pay by Check`; checkbox `aria-label="Terms and conditions"`; a link `Terms and conditions` that toggles a `<section role="region" aria-label="Terms and conditions">` with text; button `Place order` disabled until terms checked and a payment chosen → POST order → `/order-confirmation/:reference`.
Initialise `step` synchronously as `useState<Step>(user ? "addresses" : "personal")` (and advance `"personal"` → `"addresses"` in `useEffect` when `user` becomes non-null); anonymous starts at step 1. Each Continue is scoped inside its own region.

Address form fields: `<label>` `Alias`, `First name`, `Last name`, `Address`, `Postal code`, `City`, `<select>` `Country` (first option "-- please choose --", then China, France, United States), `Phone`.

## File: backend/src/schema.sql
Depends on: -
Covers: all

All tables.

## File: backend/src/auth.ts
Depends on: backend/src/schema.sql
Covers: REQ-6, REQ-7

`import type Database from "better-sqlite3"` (`db: Database.Database`); `COOKIE = "ps_session"`, hashing helpers, `sessionToken(req)`, `currentCustomer(db, req)` → `{ id, email, firstName, lastName, name }` (join Session → Customer).

## File: backend/src/seed.ts
Depends on: backend/src/schema.sql, backend/src/auth.ts
Covers: all

Insert the Seed section exactly in one transaction (`db: Database.Database`).

## File: backend/src/catalog.ts
Depends on: backend/src/schema.sql
Covers: all

Helpers (`db: Database.Database`): `combinations(db, productId)`, `productShape(db, row)`, `CART_COOKIE = "ps_cart"`, `cartToken(req)`, `cartSummary(db, token)`, `ensureCart(db, req, res)` (create Cart + Set-Cookie when missing; return token).

## File: backend/src/routes-shop.ts
Depends on: backend/src/schema.sql, backend/src/catalog.ts
Covers: REQ-1, REQ-2, REQ-3, REQ-4, REQ-7.6, REQ-7.9

`registerShopRoutes(app, db: Database.Database)`: products list/detail/search, cart get/add/update/delete (business rules).

## File: backend/src/routes-account.ts
Depends on: backend/src/schema.sql, backend/src/auth.ts, backend/src/catalog.ts
Covers: REQ-5, REQ-6, REQ-7

`registerAccountRoutes(app, db: Database.Database)`: session, registration, information update, password reset, addresses, orders (place/list/get/reorder/invoice PDF — send the PDF with `res.type("application/pdf").setHeader("Content-Disposition", ...).send(Buffer.from(pdf, "latin1"))`), wishlists.

## File: backend/src/routes.ts
Depends on: backend/src/routes-shop.ts, backend/src/routes-account.ts
Covers: all

`registerRoutes(app, db: Database.Database)` calls both.

## File: frontend/src/api.ts
Depends on: -
Covers: all

Types and wrappers over `http.ts` for every endpoint (returning `Promise<Result<T>>`); `money(n)` → `$24.00`; `artwork(product, side, color)` → an inline SVG data URI that differs by product id, side ("Front"/"Back") and color.

## File: frontend/src/store.tsx
Depends on: frontend/src/api.ts
Covers: all

Export `StoreProvider` and `useStore()`. Context: `user`, `refreshUser`, `setUser`, `cart`, `refreshCart`, `setCart`, `products` (all, loaded once), `recent: {id,name}[]` + `visit(product)`, modal state: `quickView: Product | null`, `added: { name, size, color, quantity } | null`, `signinPrompt: string` with setters. Provider loads user, cart and products on mount.

## File: frontend/src/components.tsx
Depends on: frontend/src/api.ts, frontend/src/store.tsx
Covers: all

`Layout({ forceClothes?, children })` (Global navigation per contract incl. Menu toggle state, search with suggestions, footer, modals), `ProductCard({ product })`, `Money({ name, value })`, `AddressForm({ initial, onSave, onCancel? })`, `OrderDetails({ order })`.

## File: frontend/src/pages/Home.tsx
Depends on: frontend/src/api.ts, frontend/src/store.tsx, frontend/src/components.tsx
Covers: REQ-1

`HomePage` with Carousel (local state + interval) and the regions. Do NOT wrap in `<Layout>` (`App.tsx` wraps all routes in `<Layout>`).

## File: frontend/src/pages/Catalog.tsx
Depends on: frontend/src/api.ts, frontend/src/store.tsx, frontend/src/components.tsx
Covers: REQ-2

`CategoryPage({ slug })` (filters, sort, pagination as local state, reset on mount) and `SearchPage({ q })`. Do NOT wrap in `<Layout>`.

## File: frontend/src/pages/Product.tsx
Depends on: frontend/src/api.ts, frontend/src/store.tsx, frontend/src/components.tsx
Covers: REQ-1.7, REQ-3

`ProductPage({ id })`: load product; selected size/color default to the first combination; quantity as a string state; Add to cart posts the matching combination id; on success refreshCart and open the added dialog; on error show the alert. Call `visit` when loaded. Do NOT wrap in `<Layout>`.

## File: frontend/src/pages/Cart.tsx
Depends on: frontend/src/api.ts, frontend/src/store.tsx, frontend/src/components.tsx
Covers: REQ-3.3, REQ-4, REQ-7.6

`CartPage` per contract (refresh cart on mount; `Cart summary` always stays rendered when items exist, and when empty shows "Your cart is empty."). Do NOT wrap in `<Layout>`.

## File: frontend/src/pages/Checkout.tsx
Depends on: frontend/src/api.ts, frontend/src/store.tsx, frontend/src/components.tsx
Covers: REQ-4.3, REQ-5

`CheckoutPage` with local state: step ('personal'|'addresses'|'shipping'|'payment'), selected address id, sameAddress, invoice id, form ('' | 'new' | id), shipping, payment, terms, termsOpen; loads addresses when logged in. `ConfirmationPage({ reference })`. Do NOT wrap in `<Layout>`.

## File: frontend/src/pages/Account.tsx
Depends on: frontend/src/api.ts, frontend/src/store.tsx, frontend/src/components.tsx
Covers: REQ-6, REQ-7

`LoginPage, RegistrationPage, RecoveryPage, AccountPage, InformationPage, AddressesPage, AddressFormPage({ id? }), OrdersPage, OrderPage({ reference }), WishlistsPage, WishlistPage({ id })`. Account pages redirect to `/login` when logged out. Do NOT wrap in `<Layout>`.

## File: frontend/src/App.tsx
Depends on: frontend/src/store.tsx, frontend/src/components.tsx, frontend/src/pages/Home.tsx, frontend/src/pages/Catalog.tsx, frontend/src/pages/Product.tsx, frontend/src/pages/Cart.tsx, frontend/src/pages/Checkout.tsx, frontend/src/pages/Account.tsx
Covers: all

`App` = provider + route switch (specific routes first: `/my-account/addresses/new` before `/my-account/addresses/:id/edit`), each page keyed by path, wrapped in `Layout` (`forceClothes` on `/category/clothes`).
