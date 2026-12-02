# Blueprint: ctrip

match: Ctrip travel services

## Shared context

A Ctrip-like flight booking site: accounts (password, SMS, registration), flight search and booking with optional services, orders, a personal center with reusable traveler/address/contact/invoice records, profile and security settings, flight status, reimbursement vouchers and an airport guide.

### Clocks

The browser clock is installed by the tests at `2026-07-19T08:00:00+08:00`. "Today" in the UI is the Beijing date: `new Date(Date.now() + 8 * 3600 * 1000).toISOString().slice(0, 10)` → `2026-07-19`. Countdowns compare server-provided deadlines with the browser's `Date.now()`. The server never uses its own clock for business dates; booking deadlines come from the client (`clientNow` + 30 minutes).

### Data model (`backend/src/schema.sql`)

- `User(id PK, key UNIQUE, email UNIQUE, username UNIQUE, mobile UNIQUE, password_hash nullable, name, nickname, real_name, gender, birth_date)` (text defaults '').
- `Session(token PK, user_id → User CASCADE)`
- `SmsCode(target, purpose 'login'|'register'|'email'|'phone', code, PK(target, purpose))`
- `Flight(id PK, number, origin, destination, date, airline, stops 'nonstop'|'stopover', fare, taxes, departure, arrival, on_time INTEGER)`
- `Orders(id PK, number UNIQUE, user_id nullable, flight, origin, destination, date, total, status, deadline TEXT nullable (ISO), passengers TEXT json, extras TEXT json, contact)`
- `Traveler(id PK, user_id, name, id_number)`, `Address(id PK, user_id, recipient, city, district, street, mobile)`, `Contact(id PK, user_id, name, mobile, email, is_default)`, `InvoiceTitle(id PK, user_id, type, name, taxpayer_id, vat TEXT json)`
- `StatusRecord(id PK, number, date, origin, destination, airline, departure, arrival, status, check_in, gate, carousel)`
- `StatusHistory(id PK, user_id, label, query TEXT json, UNIQUE(user_id, label))`
- `Voucher(id PK, user_id, order_number, date, status 'Pending'|'In progress'|'Completed')`

### Seed (skip when any User exists; password `Travel1234` for accounts that have an email)

Accounts `key: email / username / mobile / extra` (email `ctrip_<key>@example.com` unless noted):
`user` (username `ctrip_user`, mobile `13800000010`), `order_read`, `order_cancel`, `personal_read`, `traveler_create` (mobile 13800000024), `traveler_delete`, `traveler_batch`, `address_create`, `address_delete`, `address_batch`, `contact_search`, `contact_batch_1`, `contact_create`, `contact_delete`, `contact_batch_2`, `invoice_search`, `invoice_create` (mobile 13800000036), `invoice_vat`, `invoice_delete`, `invoice_batch`, `profile_read` (mobile 13800000013, nickname `Profile Reader`, real name `Li Ming`, gender `Male`, birth date `1990-01-01`), `profile_edit`, `password_change`, `phone_binding` (mobile 13800000018), `email_binding`, `status_history_use`, `status_history_clear`, `voucher_read`, `voucher_pending`, `voucher_history`, `history_isolation`, `traveler_edit`, `address_detail`, `traveler_search_created`, `traveler_decline`, `status_route_history`; and mobile-only accounts (no email, no password) with keys and mobiles `13800000011`, `13800000041`, `13800000042`, `13800000043`.

Flights `[number, origin, destination, date, airline, stops, fare, taxes, departure, arrival, on_time]`:
CZ3401 Chengdu Guangzhou 2026-07-21 "China Southern" nonstop 320 70 11:00 13:25 95; JD5162 Chengdu Guangzhou 2026-07-21 "Other airline" stopover 460 70 09:00 13:40 88; MU5234 Chengdu Guangzhou 2026-07-21 "Other airline" nonstop 580 70 07:30 09:55 91; CZ3401 Chengdu Guangzhou 2026-07-22 "China Southern" nonstop 320 70 11:00 13:25 95.
Calendar fares for Chengdu→Guangzhou: `{ "2026-07-21": 460, "2026-07-22": 320 }` (other dates/routes: none).

Orders (`passengers` `["Zhang San"]`, deadline for pending ones `2026-07-19T01:00:00.000Z`): `CTRIP20260721001` order_read JD5162 Chengdu→Guangzhou 2026-07-21 530 `Pending payment`; `CTRIP20260722002` order_read CZ3401 2026-07-22 390 `Not traveled`; `CTRIP20260718003` order_read MU5234 2026-07-18 650 `Pending review`; `CTRIP20260721004` order_cancel JD5162 2026-07-21 530 `Pending payment`.

Records: traveler `Li Si` / `110101199001021232` for personal_read; travelers `Zhang San` / `110101199001011237` and `Li Si` / `110101199001021232` for user; address `Zhang San`, Shanghai, Pudong New Area, `No. 100 Century Avenue`, 13800000027 for personal_read; contact `Zhang San`, 13800000017, zhang.san@example.com, default, for contact_search; invoice title Company `Shanghai Example Technology Co., Ltd.` taxpayer `91310000123456789A` for invoice_search.

Status records: JD5162 2026-07-21 Chengdu Guangzhou "Other airline" 09:00 13:40 Scheduled, check-in `H14-H25`, gate `B12`, carousel `6`; MU5234 2026-07-21 Shanghai Beijing "China Eastern" 09:00 11:30 Scheduled.

Vouchers: voucher_read `CTRIP20260718004` 2026-07-18 Completed; voucher_pending `CTRIP20260721005` 2026-07-19 Pending; voucher_history `CTRIP20260514001` 2026-05-14 Pending.

### Business rules and messages (exact)

- Password login `{ account, password, agree }`: empty account → 422 `Enter your account`; empty password → `Enter your password`; not agreed → `Agree to terms first`; account matches email (case-insensitive), username or mobile; wrong → 401 `Incorrect account or password`.
- `POST /api/codes` `{ target, purpose }`: empty target → `Enter your mobile number`; stores code `123456` (a code is valid only after sending).
- SMS login `{ mobile, code, agree }`: empty mobile → `Enter your mobile number`; empty code → `Enter your verification code`; no code sent → `Send a verification code first`; wrong → `Incorrect verification code`; not agreed → `Agree to terms first`. Success consumes the code; unknown mobiles get a new account.
- Registration verify `{ mobile, code }` (same code checks, purpose register). Register `{ mobile, code, password, confirm }`: password must have ≥ 8 chars with letters and digits → `Password must contain letters and numbers and be at least 8 characters`; mismatch → `Passwords do not match`; creates the account (mobile, password).
- Order create `{ flightId, passengers: {name, id}[], contact, agree, extras: string[], clientNow }`: each passenger needs a name (`Enter a full name`) and a valid mainland resident ID (`Enter a valid ID number`; GB 11643 checksum: weights 7,9,10,5,8,4,2,1,6,3,7,9,10,5,8,4,2, check chars `10X98765432`); contact must match `^1\d{10}$` (`Enter a valid mobile number`); `agree` required (`Agree to the booking terms first`). Total = passengers × (fare + taxes) + extras (insurance 40, baggage 60, dropoff 42, lounge 80). Status `Pending payment`, deadline = clientNow + 30 min. Number `CTRIP` + date digits + a unique suffix.
- Pay `{ method: "Alipay"|"WeChat Pay"|"Bank card" }` → status `Not traveled`. Cancel (pending only) → `Closed`. An order with user_id null is visible to anyone by number; otherwise only to its owner.
- Reusable records: traveler requires name (`Enter a full name`) and valid ID; address requires recipient, city, district, street and mobile; contact requires name and mobile; invoice title requires name, and for type Company a taxpayer ID (`Enter the taxpayer ID`). Traveler responses include `maskedId` = first 6 + `*` × (len − 10) + last 4.
- Profile: masked mobile `138****0013` (3 + `****` + last 4), masked email `c***@example.com` (first char + `***@` + domain). Update `{ nickname, realName, gender, birthDate }`.
- Change password `{ current, next, confirm }`: wrong current → 403 `Current password is incorrect`; weak → the registration message; mismatch → `Passwords do not match`; success deletes every session of the user and clears the cookie.
- Phone change verify `{ password, phone }`: wrong password → 403 `Login password is incorrect`; bad phone → `Enter a valid mobile number`; success stores a code for the phone.
- Email change: `POST /api/profile/email/code` sends a code for the account email; verify `{ code }`: empty → `Enter your verification code`; none sent → `Send a verification code first`; wrong → `Incorrect verification code`.
- Flight status `GET /api/status?mode=number&number=&date=` or `mode=route&origin=&destination=&date=`: for a logged-in user upsert StatusHistory with label = number, or `"<origin> - <destination>"`, and the query JSON.
- Vouchers: completed always listed; pending listed when within 30 days before 2026-07-19 (or 365 days with `?range=year`).

### API contract

`GET/POST/DELETE /api/session`, `POST /api/codes`, `POST /api/session/sms`, `POST /api/registrations/verify`, `POST /api/registrations`,
`GET /api/flights?origin&destination&date` → `{ flights }` (strip a trailing ` (XYZ)` code from city inputs; identical cities → 422 `Origin and destination cannot be the same`), `GET /api/flights/fares?origin&destination` → `{ fares }`, `GET /api/flights/:id`,
`POST /api/orders`, `GET /api/orders?number=` (own orders), `GET /api/orders/:number`, `POST /api/orders/:number/pay`, `POST /api/orders/:number/cancel`,
`GET /api/info/:kind?q=` (kind travelers|addresses|contacts|invoices; q filters by name contains, case-insensitive) → `{ items }`, `POST /api/info/:kind`, `PUT /api/info/:kind/:id`, `POST /api/info/:kind/delete` `{ ids }`,
`GET/PUT /api/profile`, `POST /api/profile/password`, `POST /api/profile/phone/verify`, `POST /api/profile/email/code`, `POST /api/profile/email/verify`,
`GET /api/status`, `GET /api/status/history` → `{ history: {label, query}[] }` newest first, `DELETE /api/status/history`, `GET /api/vouchers?range=`.
Item shapes: traveler `{ id, name, idNumber, maskedId }`; address `{ id, name (recipient), city, district, street, mobile }`; contact `{ id, name, mobile, email, isDefault }`; invoice `{ id, type, name, taxpayerId }`. Errors are `{ error }`.

### Accessibility contract (exact)

Global navigation on every page: `<nav aria-label="Global navigation">` with a logo link (`/`); button `Flights` toggling a dropdown with links `Flight search` (`/`) and `Flight status` (`/status`); button `More services` toggling a dropdown with links `Reimbursement vouchers` (`/vouchers`), `Airport guide` (`/airports`), `Domestic airport directory` (`/airports/domestic`), `International airport directory` (`/airports/international`); exactly one `<input type="search" aria-label="Search Ctrip">` on the whole page; logged out: links `Log in` (`/login`) and `Register` (`/register`); logged in: button `My account` (`aria-haspopup="menu"`) whose `role="menu"` opens on hover (CSS group-hover) and on click, containing links `Orders` (`/orders`) and `Personal center` (`/personal`) and `<button role="menuitem">Log out</button>`. Opening one dropdown must not cover the other buttons.
Alerts use `role="alert"`; success notices `role="status"`. Business records are `<li aria-label={"Record " + identity}>` inside the named region (list items of decorative lists must not use the "Record " prefix).

Pages:

- `/` Home: h1 `Ctrip Travel` (exactly one heading with that name); the search form (below); region `Search history` with button `Chengdu - Guangzhou` (runs that search for 2026-07-21).
- Search form (home and results): fieldset with radios `One way` (default), `Round trip`, `Multi-city`; `<label>` inputs `Origin` and `Destination` (plain text inputs; clicking opens the city dialog); button `Swap cities`; `<label>` `Departure date` (read-only input, click opens the departure calendar); for round trips `<label>` `Return date` (click opens the return calendar) followed by text `{n} days` (return − departure); otherwise a button `Add return` (sets Round trip and opens the return calendar immediately); `<label>`ed select `Cabin class` (Economy, Premium economy, Business, First); checkbox `Traveling with children`; submit button `Search flights` on home and `Update results` on results; validation alert.
- City dialog: `role="dialog" aria-label="City selection"` with tabs (`role="tab"`, `aria-selected`) `Popular` (selected first), `ABCDEF`, `GHIJ`, `KLMN`, `PQRSTUVWXYZ`; buttons per city named by the city (Popular: Chengdu, Shanghai, Beijing, Guangzhou; ABCDEF: Beijing, Chengdu, Chongqing, Changchun; GHIJ: Guangzhou, Hangzhou, Harbin, Jinan; KLMN: Kunming, Lhasa, Nanjing; PQRSTUVWXYZ: Shanghai, Shenzhen, Xi'an). Picking fills `City (CODE)` (Chengdu CTU, Shanghai SHA, Beijing BJS, Guangzhou CAN, Chongqing CKG, Changchun CGQ, Hangzhou HGH, Harbin HRB, Jinan TNA, Kunming KMG, Lhasa LXA, Nanjing NKG, Shenzhen SZX, Xi'an SIA) and closes the dialog.
- Calendars: `role="dialog"`; one button per day from the 1st of the current month for 62 days, accessible name = `YYYY-MM-DD` (aria-label), showing the day and, when known, the fare as a separate element with text `¥460`; days before today (departure) or before the departure date (return) are `disabled`. Picking a day fills the field and closes the calendar.
- `/flights` Results (search criteria kept in app state; a reload re-runs the search): h1 `Flight results`; search form; text `Children included` when that checkbox was set; region `Date bar` (rendered only while no calendar is open) with button `Previous week`, 7 day buttons named `YYYY-MM-DD` (two days before the date … plus `7 × offset`) each showing the date and fare (`¥320`) or `—`, button `Next week`, button `More dates` (opens `role="dialog" aria-label="Monthly fares"` with day buttons for the month showing fares, and `Close`); filters: checkbox `Nonstop only`, `<select aria-label="Airline">` with `All airlines` (value ''), `China Southern`, `Other airline`; sort buttons `Price: low to high`, `On-time: high to low`, `Departure: earliest first`; region `Flight list` containing either a `<ul>` with one `<li aria-label={"Flight " + number}>` per flight (no other `li` inside the list) or, when empty, text `No flights found` and button `Modify search` (→ `/`). Each flight shows number, airline, times, cities, `Nonstop`/`1 stop`, on-time %, fare `¥320` and button `Show fares` / `Hide fares`; when shown, a `<div role="region" aria-label="Fare options">` containing `<div role="group" aria-label="Economy fare">` with fare, taxes, "Free checked baggage 20 kg", text `Refund and change rules`, and button `Book` (→ `/booking/:flightId`). Picking a day in the date bar or monthly dialog sets the departure date and re-searches.
- `/booking/:flightId`: h1 `Book flight`; a summary line with number, `{origin} → {destination}`, date and time. Regions: `Travel reminders` (button `Show reminder details` revealing items with exact texts `Power banks` and `Baggage allowance` plus explanations); `Frequent passengers` (logged in only; checkbox per saved traveler named by the traveler); `Selected passengers` (when any selected: records `Record <name>`); `Passenger details` (`<label>` `Full name`, `ID number`; on input of ID number show `role="alert"` `Enter a valid ID number` while the value is non-empty and invalid; button `Add passenger` opening `role="dialog" aria-label="Add passenger"` with `Full name`, `ID number`, `Cancel`, `Save passenger`); `Contact information` (`<label>` `Contact mobile`, prefilled with the user's mobile when logged in); `Trip protection` (checkbox `Combo insurance`, button `Insurance terms` opening dialog `Insurance terms` with texts `Flight delay coverage`, `Coverage limit: ¥1000`, `How to claim`, button `Close`); `Baggage allowance` (text `Free checked baggage: 20 kg`, checkbox `Extra 10 kg`, and text `Checked baggage: 30 kg` only while checked); `Airport transfer` (`<label>` `Pickup address`, checkbox `Airport drop-off`, text `Estimated fare: ¥42`); `Airport services` (checkbox `Tianfu T2 lounge`). Checkbox `Agree to booking terms`, alerts, button `Submit order` (→ `/payment/:number`). Aside region `Fee breakdown`: `Passengers: {n}` (selected + added + 1 for the typed passenger when none selected; minimum 1), one line per checked extra `Combo insurance: ¥40` / `Extra 10 kg: ¥60` / `Airport drop-off: ¥42` / `Tianfu T2 lounge: ¥80`, `Order total: ¥{total}`, button `Fee details` toggling region `Fee details` (ticket, taxes and the same extra lines). Submit sends selected travelers, dialog-added passengers and the typed passenger (if a name or ID was typed or nobody else is selected); errors about name/ID go into Passenger details, mobile errors into Contact information, others above Submit.
- `/payment/:orderNumber`: h1 `Payment`; order number, flight number, route, total; while pending: `Time remaining` + `<span role="timer" aria-label="Time remaining">MM:SS</span>` (updates every second), text `Unpaid orders are cancelled when the timer expires`, radios `Alipay`, `WeChat Pay`, `Bank card`, button `Pay now`; after payment `role="status"` `Payment successful` and the flight number still shown.
- `/login`: h1 `Log in`; buttons `Password login` / `Verification code login` switching modes; password mode `<label>` `Account`, `Password`; SMS mode text `+86`, `<label>` `Mobile number`, button `Send code` (becomes `Resend code` after sending), `<label>` `Verification code`; checkbox `Agree to terms` (unchecked, reset when switching modes); alert; submit button `Log in`; link `Free registration` (→ `/register`). A `role="status"` flash message (e.g. after registration) is shown at the top. Success → `/`.
- `/register`: stage agreement: h1 `Register` and an inline `role="dialog" aria-label="Registration agreement and privacy policy"` with buttons `Decline` (→ `/`) and `Agree and continue`; stage verify: h1 `Verify mobile number`, `+86`, `<label>` `Mobile number`, `Send code`/`Resend code`, `<label>` `Verification code`, alert, button `Next, set password`; stage password: h1 `Set password`, `<label>` `Password`, `Confirm password`, alert, button `Complete registration` → navigate `/login` with flash `Registration successful. Log in with your new account.`.
- `/orders`: h1 `Orders`; tabs `All orders` (default), `Pending payment`, `Not traveled`, `Pending review`; `<input aria-label="Order number">` + button `Search orders` (server search, switches to All orders); region `Order list` with records `Record <number>` showing number, flight, route/date, `¥{total}`, status, button `Pay now` (pending; → payment) and button `View details` (→ `/orders/:number`).
- `/orders/:number`: h1 `Order details`; the number; region `Flight itinerary` (flight number, text `{origin} to {destination}`, date, button `Refund and change rules` revealing `Refund fee: ¥100` and `Changes allowed before departure`); region `Payment status` (status text; while pending the timer, the cancellation text, buttons `Pay now` and `Cancel order`). Cancel opens dialog `Cancel order` with buttons `Keep order` and `Confirm cancellation`.
- Personal center shell (all `/personal...` pages): side panel with link `Personal center`, button `Common information` toggling links `Travelers`, `Contacts`, `Invoice titles`, `Addresses` (rendered only when expanded), links `My information` and `Account security`; main area h1 = page title. Entering `/personal` prefetches all four lists into app state.
- `/personal` h1 `Personal center`.
- `/personal/:kind` list pages (titles `Travelers`, `Addresses`, `Contacts`, `Invoice titles`): render the prefetched list immediately, then refresh. Search (travelers: `<input aria-label="Traveler name">` + button `Search travelers`; contacts: `Contact name` + `Search contacts`; invoices: `Search invoice titles` + `Search`), button `Add <singular>` (`Add traveler`, `Add address`, `Add contact`, `Add invoice title`) opening an inline `<section role="region" aria-label="Add traveler">` form (edit uses `Edit traveler`), button `Delete selected`, region `<Plural> list` (`Traveler list`, `Address list`, `Contact list`, `Invoice title list`) with records `Record <name>` each holding a checkbox `aria-label={name}`, the name, details (traveler: masked ID; address: city, district, street; contact: mobile, email and `Default` when default; invoice: type, taxpayer ID), buttons `View address` (addresses; → `/personal/addresses/:id`), `Edit` (travelers), `Delete`; empty text `No travelers found` / `No addresses found` / … Delete opens dialog `Delete traveler` (batch: `Delete travelers`; likewise `Delete address(es)`, `Delete contact(s)`, `Delete invoice title(s)`) with buttons `Keep <singular>` and `Confirm deletion`. Form fields: traveler `Full name`, `ID number`; address `Recipient`, `City`, `District`, `Street address`, `Mobile number`; contact `Contact name`, `Mobile number`, `Email`, checkbox `Default contact`; invoice `<select>` `Type` (Personal, Company), `Invoice title`, `Taxpayer ID`, checkbox `Special VAT invoice` revealing `Registered address`, `Registered phone`, `Bank name`, `Bank account`. Save buttons: `Save traveler`, `Save address`, `Save contact`, `Save` (invoice); alert inside the form region on error; `Cancel`.
- `/personal/addresses/:id`: h1 `Address details`; region `Address details` with recipient, city, district, street, mobile.
- `/personal/profile`: h1 `My information`; display list Mobile, Email (masked), Nickname, Real name, Gender, Date of birth; button `Edit` → `<label>` `Nickname`, `Real name`, select `Gender` (Male, Female), `Date of birth`, buttons `Save`/`Cancel`.
- `/personal/security`: h1 `Account security`; text `Change your password regularly`; regions `Login password`, `Bound phone` (masked mobile), `Bound email` (masked email) each with a `<button>` `Change` (→ `/personal/security/password|phone|email`).
- `/personal/security/password`: `<label>` `Current password`, `New password`, `Confirm new password`; region `Password strength` showing `Strong` (≥10 chars with letters, digits and a symbol), `Medium` (≥8 with letters and digits) or `Weak`; alert; button `Complete`; success replaces the form with text `Password changed.`, `Sign in again` and a link to `/login` (the user is now logged out).
- `/personal/security/phone`: h1 `Verify identity`; `<label>` `Login password`, `New phone`; alert; button `Next, verify new phone` → h1 `Verify new phone`, `<label>` `Verification code`, text `Code sent to {phone}`.
- `/personal/security/email`: h1 `Change email`; text with the masked current email; button `Send verification code`; `<label>` `Verification code`; alert; button `Next, verify new email` → shows `<label>` `New email`.
- `/status`: h1 `Flight status`; radios `Flight number` (default) / `Route`; number mode `<input aria-label="Flight number">`; route mode `<label>` `Origin`, button `Swap cities`, `<label>` `Destination`; both modes `<label>` `Departure date` (plain text input YYYY-MM-DD); button `Search`; region `Search history` (buttons per history label, button `Clear history` when non-empty, text `No search history` when empty; logged-out users see the empty text); after a number search region `Flight details` with labelled values (flight, From origin, To destination, Status, Check-in counters, Boarding gate) and a nested region `Baggage carousel` holding the carousel number; after a route search region `Flight status results` with records `Record <number>` showing number, airline, origin, destination, departure, arrival, status. Switching mode clears results. Clicking a history entry fills the fields (mode, number/cities, date) and runs it.
- `/vouchers`: h1 `Reimbursement vouchers`; tabs `Pending` (default), `In progress`, `Completed`; region `Pending vouchers` / `In-progress vouchers` / `Completed vouchers` with records `Record <order>` (order, date, status) or text `No vouchers available`; on Pending a button `View more orders from the past year` (reloads with range=year); region `Issuance rules` mentioning `365 days`.
- `/airports`, `/airports/domestic`, `/airports/international`: h1 `Airport guide`; region `Popular airports` with links `Beijing Capital Airport` (→ `/airport/beijing-capital`), `Shanghai Pudong Airport`, `Guangzhou Baiyun Airport`; region `Today weather` with texts `Beijing`, `-5°C to 3°C` and link `Boarding process`; tabs (links with `role="tab"`, `aria-selected`) `Domestic airports` (→ `/airports/domestic`, default) and `International and Hong Kong, Macau, Taiwan airports` (→ `/airports/international`); the selected tab's region with the same name: Domestic shows letter buttons `B`, `C`, `G`, `S` (default C) and city links (B: Beijing, Baotou; C: Chengdu, Chongqing, Changchun; G: Guangzhou, Guilin; S: Shanghai, Shenzhen); International shows link `Hong Kong International Airport`.
- `/airport/:code`: h1 `Beijing Capital Airport`; tabs `Overview` (selected by default), `Transportation`, `Phone numbers`; Overview region `Airport overview` with texts `Beijing`, `3 runways`, `China's first national gateway`; Transportation region `City buses` with record `Record Fangzhuang line` containing separate texts `Fangzhuang line`, `Fangzhuang`, `06:00`, `21:00`, `30 minutes`; Phone numbers: record `Record Medical first aid center` with `010-64541100`.

## File: backend/src/schema.sql
Depends on: -
Covers: all

All tables.

## File: backend/src/auth.ts
Depends on: backend/src/schema.sql
Covers: REQ-1, REQ-6

`import type Database from "better-sqlite3"` (`db: Database.Database`); `COOKIE = "ctrip_session"`, hashing helpers, `sessionToken(req)`, `currentUser(db, req)` → `{ id, name, email, mobile }`, `startSession(db, res, userId)`.

## File: backend/src/seed.ts
Depends on: backend/src/schema.sql, backend/src/auth.ts
Covers: all

The Seed section exactly, in one transaction (`db: Database.Database`).

## File: backend/src/routes-account.ts
Depends on: backend/src/schema.sql, backend/src/auth.ts
Covers: REQ-1, REQ-6

`registerAccountRoutes(app, db: Database.Database)`: session, codes, SMS login, registration, profile, password/phone/email change — with every message above.

## File: backend/src/routes-travel.ts
Depends on: backend/src/schema.sql, backend/src/auth.ts
Covers: REQ-2, REQ-3, REQ-4, REQ-7, REQ-8

`registerTravelRoutes(app, db: Database.Database)`: flights, fares, orders (create/list/get/pay/cancel), status + history, vouchers.

## File: backend/src/routes-info.ts
Depends on: backend/src/schema.sql, backend/src/auth.ts
Covers: REQ-3.2, REQ-3.10, REQ-5

`registerInfoRoutes(app, db: Database.Database)`: the four reusable record kinds through one table-driven implementation (list with q, create, update, batch delete), only the session user's rows. Normalize Express `req.params.*` (`Array.isArray(p) ? p[0] : p`) so strict TS passes.

## File: backend/src/routes.ts
Depends on: backend/src/routes-account.ts, backend/src/routes-travel.ts, backend/src/routes-info.ts
Covers: all

`registerRoutes(app, db: Database.Database)` calls the three.

## File: frontend/src/api.ts
Depends on: -
Covers: all

Types and wrappers over `http.ts` for every endpoint (returning `Promise<Result<T>>`); `validResidentId(id)`; `beijingToday()`; `addDays(date, n)`.

## File: frontend/src/store.tsx
Depends on: frontend/src/api.ts
Covers: all

Export `AppProvider` and `useStore()`. Context: `user`, `refreshUser`, `setUser`, `flash` + `setFlash` (shown once on the next page), `search` criteria `{ trip, origin, destination, date, returnDate, cabin, children }` + `setSearch`, `results: Flight[] | null`, `fares`, `runSearch(criteria)` (validates identical cities client-side too, calls the API, stores results and fares, navigates to `/flights` when not there; on 422 stores the error), `lists: Record<kind, Item[]>` + `prefetchLists()` + `setList(kind, items)`. Provider loads the session on mount.

## File: frontend/src/components.tsx
Depends on: frontend/src/api.ts, frontend/src/store.tsx
Covers: all

`Layout({ children })` (global navigation per contract), `Alert`, `Countdown({ deadline })`, `PersonalShell({ title, children })`.

## File: frontend/src/pages/Search.tsx
Depends on: frontend/src/api.ts, frontend/src/store.tsx, frontend/src/components.tsx
Covers: REQ-2

`SearchForm({ results, onCalendarOpenChange? })` (city dialog, calendars, trip types; local open-state for dialogs; fields are controlled by the store's search criteria), `HomePage`, `ResultsPage` (date bar, monthly dialog, filters, sorting, fare expansion as local state; when `results` is null on mount, run the search from the store criteria). Do NOT wrap in `<Layout>`. Render `Book` (inside `Economy fare`) and `Modify search` strictly as `<button type="button" onClick={() => navigate(...)}>` (NOT `<Link>`). Omit region `Date bar` whenever a departure/return calendar or `Monthly fares` dialog is open so date buttons never duplicate.

## File: frontend/src/pages/Booking.tsx
Depends on: frontend/src/api.ts, frontend/src/store.tsx, frontend/src/components.tsx
Covers: REQ-3

`BookingPage({ flightId })` and `PaymentPage({ orderNumber })` per contract. The booking page loads the flight and, when logged in, the traveler list; contact mobile initialises from the user once. Do NOT wrap in `<Layout>`.

## File: frontend/src/pages/Account.tsx
Depends on: frontend/src/api.ts, frontend/src/store.tsx, frontend/src/components.tsx
Covers: REQ-1

`LoginPage`, `RegisterPage` per contract. Do NOT wrap in `<Layout>`.

## File: frontend/src/pages/Orders.tsx
Depends on: frontend/src/api.ts, frontend/src/store.tsx, frontend/src/components.tsx
Covers: REQ-4

`OrdersPage`, `OrderPage({ number })`. Do NOT wrap in `<Layout>`. Render tabs `All orders`, `Pending payment`, `Not traveled`, `Pending review` inside `role="tablist"` with `<button type="button" role="tab" aria-selected={...}>`, and render `Pay now` and `View details` as `<button type="button" onClick={() => navigate(...)}>`.

## File: frontend/src/pages/Personal.tsx
Depends on: frontend/src/api.ts, frontend/src/store.tsx, frontend/src/components.tsx
Covers: REQ-5

`PersonalPage` (calls `prefetchLists()` on mount), `ListPage({ kind })` (table-driven per kind), `AddressPage({ id })`. Wrap in `PersonalShell`, NEVER `<Layout>`.

## File: frontend/src/pages/Profile.tsx
Depends on: frontend/src/api.ts, frontend/src/store.tsx, frontend/src/components.tsx
Covers: REQ-6

`ProfilePage`, `SecurityPage`, `SecurityChangePage({ kind })`. Wrap in `PersonalShell`, NEVER `<Layout>`.

## File: frontend/src/pages/Services.tsx
Depends on: frontend/src/api.ts, frontend/src/store.tsx, frontend/src/components.tsx
Covers: REQ-7, REQ-8, REQ-9

`StatusPage`, `VouchersPage`, `AirportsPage({ directory })`, `AirportPage({ code })`. Do NOT wrap in `<Layout>` (`App.tsx` wraps all routes in `<Layout>`). Tabs on `/vouchers` and `/airport/:code` use `role="tab"` + `aria-selected`.

## File: frontend/src/App.tsx
Depends on: frontend/src/store.tsx, frontend/src/components.tsx, frontend/src/pages/Search.tsx, frontend/src/pages/Booking.tsx, frontend/src/pages/Account.tsx, frontend/src/pages/Orders.tsx, frontend/src/pages/Personal.tsx, frontend/src/pages/Profile.tsx, frontend/src/pages/Services.tsx
Covers: all

`App` = provider + Layout + route switch, specific routes first: `/flights`, `/booking/:flightId`, `/payment/:orderNumber`, `/login`, `/register`, `/orders/:number`, `/orders`, `/personal/profile`, `/personal/security/:kind`, `/personal/security`, `/personal/addresses/:id`, `/personal/:kind`, `/personal`, `/status`, `/vouchers`, `/airports/:directory`, `/airports`, `/airport/:code`, `/`. Each page keyed by path; logged-out visitors to `/orders` and `/personal...` go to `/login` once the session is known.
