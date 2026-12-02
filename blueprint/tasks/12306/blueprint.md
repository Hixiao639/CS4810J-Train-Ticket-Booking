# Blueprint: 12306

match: 12306 railway travel

## Shared context

A 12306-like railway ticketing site: accounts with recovery, train search with filters/sorting and transfer plans, booking with passenger selection, confirmation and payment with a seat-lock countdown, an order center (unpaid, upcoming, history, refund), personal information and security settings, frequent passengers, and a travel guide.

### Clock

The service day is `2026-07-21` (Asia/Shanghai). The server uses `TODAY = "2026-07-21"` for booking dates. The ticket sale window is 2026-07-21 … 2026-08-04 inclusive. The payment countdown uses real elapsed time: an order's lock deadline is `Date.now() + 20 minutes` on the server at confirmation; the API returns `remaining` = `(deadline - Date.now()) / 1000` computed on each request, fractional and NOT rounded (never restarts). The client shows `Math.floor` of the time left, so the value after a reload is never larger than before it.

### Data model (`backend/src/schema.sql`)

- `User(id PK, username UNIQUE, email, mobile UNIQUE, password_hash, name, passport UNIQUE, nationality DEFAULT 'China', gender DEFAULT 'Male', birth, expiration, passenger_type DEFAULT 'Adult', security_email)`
- `Session(token PK, user_id → User CASCADE)`
- `Passenger(id PK, user_id → User CASCADE, name, passport, nationality, gender, birth, expiration, email, mobile, passenger_type, UNIQUE(user_id, passport))`
- `Train(id PK, number, date, from_city, to_city, from_station, to_station, departure, arrival, duration INTEGER minutes, seats TEXT json, refund_deadline nullable, UNIQUE(number, date))` — seats: `{ "Business-class seat": [price, left], "First-class seat": [...], "Second-class seat": [...], "Standing ticket": [...] }` where left is a number or `"Enough"`.
- `Plan(id PK, date, from_city, to_city, data TEXT json)` — `{ first: Segment, second: Segment, wait, total, via }`, `Segment = { number, from, to, departure, arrival, duration, price }`.
- `Orders(id PK, user_id, train_id, passengers TEXT json [{name, passport, seat, type, price}], total REAL, status 'Unpaid'|'Paid'|'Cancelled'|'completed'|'refunded', booked_on, deadline INTEGER ms nullable)`

### Seed (skip when any User exists; every account password `Password123!`, email `<username>@example.com`, name = username, nationality China, gender Male, birth 1990-01-01, expiration 2030-12-31, security_email = email)

Accounts (username, passport, mobile; when not given use passport `H2026` + 4-digit (100 + index) and mobile `1390000` + 4-digit (100 + index), index = position in this list):
registered_user P20260010 13800000010; reset_user P20260011; reset_mismatch_user P20260012; personal_center_user (mobile 13800000020); orders_empty_user; orders_unpaid_user; orders_upcoming_user; orders_refund_user; orders_history_user; orders_cancelled_user; orders_cancel_center_user; orders_unpaid_dismiss_user; profile_user (mobile 13800000030); profile_essential_user; profile_invalid_password_user; profile_contact_user; profile_additional_user; profile_mailbox_update_user; profile_mobile_update_user (mobile 13800000032); security_password_change_user; security_password_user; passenger_manager_user; bookable_user; booking_submit_user; booking_confirm_user; booking_edit_user; booking_payment_user; booking_cancel_user; booking_paid_user; booking_unpaid_user; booking_upcoming_user; booking_cancelled_user.

Trains (for both 2026-07-21 and 2026-07-22, Shanghai → Beijing):
- G1001 Shanghai Hongqiao → Beijing South 08:00–13:00, 300 min; seats Business 1870/1, First 967/0, Second 576/0, Standing 576/"Enough".
- G1002 Shanghai → Beijing 13:00–19:00, 360; Business 1950/5, First 1010/12, Second 600/40, Standing 600/Enough.
- K1003 Shanghai → Beijing South 00:30–15:30, 900; Business 620/0, First 420/6, Second 200/Enough, Standing 200/Enough.
Additional: G2002 2026-07-22 Shanghai Hongqiao → Beijing 18:00–23:30, 330, Business 1800/3, First 930/8, Second 553/20, Standing 553/Enough, refund deadline `2026-07-22T00:00:00+08:00`; G3001 2026-07-21 Beijing → Shanghai (Beijing South → Shanghai Hongqiao 09:00–13:30, 270, Business 1748/4, First 933/10, Second 553/30, Standing 553/Enough); G3002 2026-07-21 Beijing South → Shanghai 15:00–20:00, 300, Business 1748/2, First 933/6, Second 553/18, Standing 553/Enough; G1001 2026-07-19 (history, all seats 0).
Plans 2026-07-21 Yancheng → Lhasa: D2001 Yancheng→Beijing 08:00–12:00 240 min CNY 200, wait 60, Z21 Beijing→Lhasa 13:00–19:00 1800 min CNY 400, total 2100; D2002 Yancheng→Xian 06:00–11:00 300 min CNY 180, wait 120, Z22 Xian→Lhasa 13:00–16:00 1620 min CNY 420, total 2040; D2003 Yancheng→Chengdu 07:00–12:00 300 CNY 260, wait 20, Z23 Chengdu→Lhasa 12:20–22:00 2020 CNY 380, total 2340.
History order for orders_history_user: G1001 2026-07-19 train, passenger `Historical Passenger` P20260099 Business-class seat Adult price 1870, total 1870, status `completed`, booked_on 2026-07-18.

### Business rules and messages (exact)

- Registration required fields: nationality (not "Please select"), name, passport, expiration, birth, gender, username, password, confirm, email → `Please fill in all required fields.`; then duplicate passport → `Passport number already exists.`; duplicate username → `Username already exists.`; mismatch → `Passwords do not match.`; bad email → `Invalid email address format.`; not agreed → `Please agree to the Terms of Service and Privacy Policy.`. Success 201; does not log in.
- Login `{ account, password }`: either empty → `Please enter your username/email/phone number and password.`; unknown (username, email case-insensitive, or mobile) → `User not found.`; wrong password → `Incorrect password.`.
- Recovery `{ email, passport }` → missing → `Please enter your email and ID number.`; mismatch → `Email address and ID number do not match.`; then with `{ password, confirm }`: mismatch → `Passwords do not match.`; success updates the password.
- Train search: date outside the window → `Please choose a departure date from 2026-07-21 through 2026-08-04.`; from not one of Shanghai, Beijing, Yancheng, Lhasa → `Please enter a valid departure place.`; to likewise → `Please enter a valid arrival place.` (check in this order). Response `{ trains, plans }`; plans only when there are no direct trains, only plans with wait ≥ 30, sorted by total ascending, at most 10.
- Orders: create `{ trainId, passengers: [{ name, passport, seat, type }] }`: none → `Please select at least one passenger.`; a selected class with 0 left → `Sorry, there are no tickets available for the selected ticket class.`; price per passenger = the class price; total = sum. A new order for a train REPLACES the account's existing non-completed orders on that same train. Inventory is never decremented. Status `Unpaid`, booked_on TODAY, deadline now + 20 min. Pay (Unpaid only) → `Paid`; cancel (Unpaid) → `Cancelled`; refund (Paid) → `refunded`.
- Order categories: uncompleted = Unpaid + Cancelled; upcoming = Paid; history = completed + refunded. Filters `mode=booking|departure`, `start`, `end` (inclusive on booked_on or train date), `keyword` (case-insensitive substring of order id, train number or passenger names); a keyword with no letter/digit → 422 `Please enter a valid search condition.`.
- Profile sections: essential `{ gender, password }` — password must be ≥ 8 chars with letters and digits else `Please enter a valid password.` (saves gender and new password); contact `{ email }` (bad → `Invalid email address format.`); additional `{ passengerType: Adult|Child }`.
- Password change `{ current, next, confirm }`: any empty → `Please fill in all password fields.`; wrong current → `Incorrect current password.`; mismatch → `New passwords do not match.`.
- Mailbox `{ email, password }`: empty → `Please fill in the new email and password.`; wrong password → `Incorrect password.`; bad email → `Invalid email address format.`; success updates security_email.
- Mobile `{ mobile, password }`: empty → `Please fill in the new mobile number and password.`; wrong password → `Incorrect password.`; not `^1\d{10}$` → `Invalid mobile number format.`.
- Passengers: required fields (nationality, name, passport, expiration, birth, gender, email, mobile, passengerType) → `Please fill in all required fields.`; passport equal to the holder's, or existing with a different name → `Passport number already exists.`; same name + passport already saved → success (idempotent); bad email → `Invalid email address format.`; bad mobile → `Invalid mobile number format.`. List = holder row first (name = username, passport, mobile, holder: true) then passengers. Delete `{ ids }` (never the holder).

### API contract

`GET/POST/DELETE /api/session`, `POST /api/users`, `POST /api/recovery`, `GET/PUT /api/profile` (profile `{ username, name, gender, nationality, idType: "Foreign passport", passport, email, mobile, maskedMobile: "(+86) 138****0030", passengerType, securityEmail }`), `POST /api/profile/password|mailbox|mobile`, `GET/POST /api/passengers`, `POST /api/passengers/delete`, `GET /api/trains?from&to&date`, `GET /api/trains/:id`, `GET /api/orders?category&mode&start&end&keyword`, `POST /api/orders`, `GET /api/orders/:id`, `POST /api/orders/:id/pay|cancel|refund`. Order shape `{ id, train (full train), passengers, total, status, bookedOn, remaining (seconds, null unless Unpaid) }`. Errors `{ error }`.

### Accessibility contract (exact)

Header on every page: `<img alt="12306 logo">`; logged out: links `Login` (`/login`), `Register` (`/register`); logged in: the username and a LINK `Sign Out` (`<a href="/">` whose click logs out, sets flash `Logout successful.` and navigates home); link `My 12306` (→ `/center`; logged-out visitors of center pages are redirected to `/login`) that on hover (logged in) shows `<div role="region" aria-label="My 12306 quick entries">` with links `Order center` (→ `/center/orders/uncompleted`), `User information` (→ `/center/info`), `Account security` (→ `/center/security`), `My passengers` (→ `/center/passengers`). Main `<nav aria-label="Main">` with links `Home` (`/`), `Booking` (`/results/Beijing/Shanghai/2026-07-21`; hover dropdown with links `Tickets` (same target) and `Refund` (→ `/center/orders/upcoming`)), `Travel guide` (`/guide/ticketing`; hover dropdown `<div role="region" aria-label="Travel guide categories">` with one `<section role="region" aria-label={category}>` per category, each with exactly 4 question links (→ `/guide/<cat>/<question>`) and one link `More` (→ `/guide/<cat>`)). Dropdowns use CSS `group-hover` (hidden otherwise).
Flash messages render under the header as `<p role="status">` and survive exactly one navigation.

Guide data: ticketing "Ticketing": book-online `How to book tickets online?`, pay `How to pay for tickets?`, seats `How to choose seats?`, children `How to buy tickets for children?`; refund "Endorsement and refund": change-refund `How to change or refund tickets?`, refund-fee `How are refund fees calculated?`, endorse `How to endorse a ticket?`, refund-time `When will my refund arrive?`; misc "Miscellaneous": status `How to check train status?`, app `How to use 12306 mobile app?`, luggage `What luggage can I carry?`, lost `How to report lost items?`.

Pages:
- `/` Home: region `Home banners` with one `<img alt="Banner N">` (N = 1, 2, 3; starts at 1) and button `Next banner`; the search form; region `Quick Guide` with links `How to book tickets online?`, `How to change or refund tickets?`, `How to check train status?`, `How to use 12306 mobile app?` (to their guide anchors) and `More` (→ `/guide/ticketing`).
- Search form (home and results): `<section role="region" aria-label="Ticket search">` with `<input placeholder="From">`, `<input placeholder="To">` (no labels needed), `<label htmlFor>` `Date` + text input (placeholder YYYY-MM-DD, typing allowed), button `Search`, and an error `role="alert"`. Location picker for From/To: clicking the input opens tabs `Popular`, `ABCDE`, `FGHIJ`, `KLMNO`, `PQRST`, `UVWXYZ` (`role="tab"`, aria-selected) with city buttons named `Shanghai (上海)`, `Beijing (北京)`, `Yancheng (盐城)`, `Lhasa (拉萨)` (Popular: all four; ABCDE: Beijing; KLMNO: Lhasa; PQRST: Shanghai; UVWXYZ: Yancheng); typing shows a heading `Top destinations` and the cities whose pinyin (`shanghai`, `beijing`, `yancheng`, `lhasa`) or English name starts with the text, or whose Chinese name contains it. Picking fills the English city name and closes the picker. Clicking Date opens a picker with buttons named `2026-07-21` … `2026-08-04`. Search validates on the client with the same rules/messages as the API, then navigates `/results/:from/:to/:date`.
- `/results/:fromCity/:toCity/:travelDate`: search form prefilled from the route; text `{From} ({中文}) - {To} ({中文})` and `{n} results` (n = filtered trains); region `Travel dates` (rendered only while no picker is open) with date buttons 2026-07-21 … 2026-08-04 (click → that route/date); region `Filter` with `<div role="group" aria-label="Train type">` holding checkboxes `All`, `G/C/D`, `Other` (single choice; checking G/C/D or Other selects it, checking All clears), `<label>`ed selects `From Station` (All + distinct from stations), `To Station` (All + distinct to stations), `Departure time` (`00:00-24:00`, `00:00-06:00`, `06:00-12:00`, `12:00-18:00`, `18:00-24:00`; start inclusive, end exclusive); when there are trains a `<table>` with column headers `Train No.`, and buttons `Departure Time`, `Travel time`, `Arrival Time` inside their `<th>` (first click ascending, second descending, by departure / duration / arrival), and `Price`; each row: cell with the train number alone, departure + from station, duration `5h 0m`, arrival + to station, price cell listing `{class} CNY {price} · {n left | None | Enough}` per class, and button `Book` (disabled only when all classes are 0). When none: `<img alt="No trains">` and text `sorry, according to your inquiry condition, there is no train at present.`. When plans exist: `<section role="region" aria-label="Transfer plans">` with buttons `Departure Time` (first segment departure), `Travel time` (total), `Arrival Time` (second segment arrival) toggling asc/desc, and one `<article>` per plan showing each segment as separate elements: number (its own element containing only e.g. `D2001`), from, departure, `→`, to, arrival, duration, `CNY {price}`; between them `Transfer waiting {h}h {m}m`; then `Total travel time: {total} minutes` and an enabled button `Book`. Anonymous `Book` opens `role="dialog" aria-label="Login"` with `<img alt="Login">`, heading `Login`, inputs with placeholders `Email/Username/Mobile number` and `Password`, button `LOGIN` (logs in, closes, flash `Login successful`), links `Forgot your password` (`/recovery`) and `No account yet? Register now.` (`/register`), button `Close`. Logged-in `Book` → `/book/:trainId`.
- `/login`: h1 "Account login"; inputs with placeholders `Email/Username/Mobile number` and `Password`; error alert; button `LOGIN` → success: flash `Login successful`, navigate `/`; links `Forgot password?` (`/recovery`) and `No account yet? Register now.` (`/register`).
- `/register`: `<label>`ed `Nationality` select (`Please select` default, China, United States, Japan), text inputs `Name`, `Passport number`, `Passport expiration date`, `Date of birth`, `<fieldset role="group" aria-label="Gender">` radios `Male`/`Female`, inputs `Username`, `Password` (type password), `Confirm Password` (type password), `Email address`; checkbox with `aria-label="I have read and agree to abide by Terms of Service and Privacy Policy of 12306.cn."` next to text containing exactly one link `Terms of Service` (`/terms`) and one link `Privacy Policy` (`/privacy`); error alert; button `Register` → success shows flash `Registration successful.` on the same page (no login).
- `/terms`, `/privacy`: h1 `Terms of Service` / `Privacy Policy` with a paragraph.
- `/recovery`: step 1 `<label>` `Email:`, `ID number:`; step 2 `New password:` and `Confirm new password:` (type password); alert; button `submit` (both steps). Success → flash `Password reset successfully.` → `/login`.
- `/book/:trainId`: `<section role="region" aria-label="Train Information">` with h2 `Train Information:`, date, train number, cities with stations and times, and the four lines `business-class seat ( ￥1870.0 ) 32% off 1 left`, `first-class seat ( ￥967.0 ) 24% off None left`, `second-class seat ( ￥576.0 ) 27% off None left`, `standing ticket ( ￥576.0 ) 27% off Enough left` (price with one decimal; discounts 32/24/27/27; `n left` / `None left` / `Enough left`). Section h2 `Passenger Information:` with one checkbox per frequent passenger (holder and saved passengers) named by the passenger name; `<table aria-label="Booking passengers">` with headers `Ticket class`, `Ticket type`, `Name`, `ID type`, `ID number`, `Nationality`, `Operation` and one row per selected passenger: select `aria-label="Ticket class"` (Business-class seat default, First-class seat, Second-class seat, Standing ticket), select `aria-label="Ticket type"` (Adult, Child), name, `Foreign passport`, passport (its own cell), nationality, button `Delete` (removes from selection and unchecks). Link `I have read and agree to the Terms of Service` (`/terms`); error alert; buttons `Previous step` (back to results) and `Place order` (client validation: none → `Please select at least one passenger.`; a selected class with 0 left → `Sorry, there are no tickets available for the selected ticket class.`; else open `role="dialog" aria-label="Please confirm the following information."` showing train and passengers with buttons `Edit` (close) and `Confirm` (POST order → flash `Order submitted successfully.` → `/pay/:orderId`)).
- `/pay/:orderId`: when Unpaid: text `Seats are locked, Time remained to complete your payment:` and `<div role="region" aria-label="Payment countdown">MM:SS</div>` (only that text; `end = Date.now() + remaining * 1000` fixed at mount, re-render every 500 ms, show `Math.floor((end - Date.now()) / 1000)` — never `Math.round`); `<section role="region" aria-label="Order details">` with train, passengers (name, passport, seat, type, `￥1870.00`), status; `<section role="region" aria-label="Payment information">` with `Total: ￥{total.toFixed(2)}` and, when Unpaid, buttons `Pay` (→ flash `Payment successful.`, reload) and `Cancel` (→ flash `Order cancelled successfully.`, reload).
- Center shell (all `/center...`): `<nav aria-label="Personal center menu">` with links (always visible) `Personal Center` (`/center`), `Order center`, `Ticket orders` (both → `/center/orders/uncompleted`), `Personal`, `User information` (both → `/center/info`), `Account security` (`/center/security`), `Verify mobile number` (`/center/mobile`), `Information management`, `My Passengers` (both → `/center/passengers`).
- `/center`: `<section role="region" aria-label="Notice">` with `<img alt="Notice">`, "Welcome, {username}" and link `ticket booking` (→ default results).
- `/center/orders/:orderTab` (uncompleted|upcoming|history): tabs (`role="tab"` buttons navigating to the tab route, `aria-selected`) `Uncompleted orders`, `Upcoming trips`, `History orders`; on upcoming/history a filter bar: `<label>`ed select `Order date type` (values booking "Search by booking date", departure "Search by departure date"), `<label>` `Start date`, `<label>` `End date`, input placeholder `Order number/train number/name`, button `Search`; on history a link `Search tickets` (default results) above the list; error alert; when the (filtered) list is empty: `<img alt="No orders">`, the message and link — uncompleted: `You don't have uncompleted orders.` + `You can book your tickets and plan your trips.`; upcoming/history: `You don't have any bookings or we can't access your bookings at this time.` + `You can make travel plans through the ticket reservation function.` (links → default results). Uncompleted/upcoming table headers `Train No.`, `Departure date`, `Departure station`, `Arrival station`, `Passenger`, `Seat`, `Price`, `Status`, `Operation`; one row per passenger with the train number in its own cell and the status text; Unpaid rows: buttons `Pay` (→ `/pay/:id`) and `Cancel` (opens `role="dialog" aria-label="Are you sure you want to cancel this order?"` with buttons `Cancel` (close) and `Confirm` (cancel → flash `Order cancelled successfully.` → reload)); Paid rows: button `Refund` → shows `<section role="region" aria-label="Refund information">` with train number, date, route, `Refund amount: ￥{total}`, buttons `Confirm refund` (refund → flash `Refund successful`, show link `View History orders` (→ `/center/orders/history`), reload) and `Close`. History table headers `Train Information`, `Passenger Information`, `Seat Information`, `Price`, `Status`, `Total Price`; train cell has the number in its own element, date, stations.
- `/center/info`: regions `Essential information` (Account number, Name, Gender, Nationality, ID type `Foreign passport`, ID number; button `Edit` → gender radios in `role="group" aria-label="Gender"`, `<label>` `Password` (type password) and button `Save`; error text inside the region), `Contact information` (`Email: …`; Edit → `<label>` `Email`, Save), `Additional information` (`Passenger type: Adult`; Edit → `<label>`ed select `Passenger type` Adult/Child, Save). Each region has its own Edit/Save; after save return to display mode.
- `/center/security`: link `Login password` (→ `/center/security/password`); region `Security mailbox` showing the security email once (button `Edit` → current address text, `<label>` `New e-mail:` (placeholder `Please enter a new email address.`), `<label>` `Confirm your password:` (type password, placeholder `Correct password input to modify personal information`), buttons `Cancel` and `Determine`; success flash `Security mailbox updated successfully.` and back to display); region `Mobile number` with masked mobile and a link to verify.
- `/center/security/password`: `<label>` `Current password:`, `New password:`, `Confirm your password:` (type password); buttons `Cancel` (→ security) and `Determine` (success flash `Password changed successfully.`); errors as alert.
- `/center/mobile`: one paragraph `Current mobile number: (+86) 138****0030`; `<label>`ed select `Region code` with options `(+86)` (default) and `(+852)`; `<label>` `new mobile number:` (placeholder `new mobile number.`), `<label>` `Confirm your password:` (type password, placeholder `Please enter the login password`); buttons `Cancel`, `Determine` (success flash `Mobile number updated successfully.`); errors as alert.
- `/center/passengers`: input placeholder `Please enter passenger name` with a button `×` (clears and shows all) and button `Search` (filters by name or passport, case-insensitive substring); table with headers: a header cell containing a checkbox `All` (checks every deletable row), `Name`, `ID type`, `ID number`, `Mobile number`, `Operation`; rows: checkbox `aria-label={"Select " + passport}` (not for the holder), name, `Foreign passport`, passport (own cell), mobile, button `Delete` (not for the holder) → dialog `Are you sure you want to delete this passenger?` with `Cancel` / `Confirm` (flash `Passenger deleted successfully.`); button `Add new passengers` → `role="dialog" aria-label="Add new passengers"` with `<label>`ed select `Nationality` (`Please select`, China, United States), inputs `Name`, `Passport number`, `Passport expiration date`, `Date of birth`, `role="group" aria-label="Gender"` radios Male/Female, `Email address`, `Mobile number`, select `Passenger type` (Adult default, Child), error alert inside the dialog, buttons `Cancel` and `Determine` (success: close, flash `Passenger added successfully.`, reload); button `Batch deletion` → dialog `Are you sure you want to delete the selected passengers?` with `Cancel` / `Confirm` (flash `Passengers deleted successfully.`).
- `/guide/:category` and `/guide/:category/:question`: h1 `Travel guide`; tabs as links with `role="tab"`, `id="tab-<cat>"`, `aria-selected`, names `Ticketing`, `Endorsement and refund`, `Miscellaneous`; one `role="tabpanel"` with `aria-labelledby="tab-<cat>"` containing each question of the category as an `<h3 id="q-<question>">` followed by several paragraphs (enough height that later questions are below the fold). When a question is in the route, scroll its heading into view (`scrollIntoView({ block: "center" })`) after render.

## File: backend/src/schema.sql
Depends on: -
Covers: all

All tables.

## File: backend/src/auth.ts
Depends on: backend/src/schema.sql
Covers: REQ-2, REQ-5, REQ-6

`import type Database from "better-sqlite3"` (`db: Database.Database`); `COOKIE = "rail_session"`, hashing helpers, `sessionToken(req)`, `currentUser(db, req)` → `{ id, name (username), email }`, `startSession(db, res, userId)`.

## File: backend/src/seed.ts
Depends on: backend/src/schema.sql, backend/src/auth.ts
Covers: all

The Seed section exactly, in one transaction (`db: Database.Database`).

## File: backend/src/routes-account.ts
Depends on: backend/src/schema.sql, backend/src/auth.ts
Covers: REQ-2, REQ-6, REQ-7

`registerAccountRoutes(app, db: Database.Database)`: session, registration, recovery, profile and its changes, passengers.

## File: backend/src/routes-travel.ts
Depends on: backend/src/schema.sql, backend/src/auth.ts
Covers: REQ-3, REQ-4, REQ-5, REQ-8

`registerTravelRoutes(app, db: Database.Database)`: trains, orders (with the replace rule, categories and filters).

## File: backend/src/routes.ts
Depends on: backend/src/routes-account.ts, backend/src/routes-travel.ts
Covers: all

`registerRoutes(app, db: Database.Database)` calls both.

## File: frontend/src/api.ts
Depends on: -
Covers: all

Types and wrappers over `http.ts` (each wrapper returns `Promise<Result<T>>`); `CITIES` table `[english, chinese, pinyin, group]`; `GUIDE` table; `SALE_DATES` (2026-07-21 … 2026-08-04); `validateSearch(from, to, date)` returning the exact message or "".

## File: frontend/src/store.tsx
Depends on: frontend/src/api.ts
Covers: all

Export `AppProvider` and `useStore()`. Context: `user`, `loaded`, `refreshUser`, `setUser`, `flash` + `setFlash(message)` (shown on the current page and the next page only).

## File: frontend/src/components.tsx
Depends on: frontend/src/api.ts, frontend/src/store.tsx
Covers: all

`Layout({ children })` (header, nav with dropdowns, flash; `My 12306` link navigates to `/center` when logged in or `/login` when logged out), `SearchForm({ initial, onPickerOpenChange? })` (pickers as local state; notifies parent when any From/To/Date picker is open), `CenterShell({ children })` (redirects immediately to `/login` when `loaded && !user` and renders `null` while `!user`), `Alert`, `Countdown({ seconds })`.

## File: frontend/src/pages/Public.tsx
Depends on: frontend/src/api.ts, frontend/src/store.tsx, frontend/src/components.tsx
Covers: REQ-1, REQ-2, REQ-9

`HomePage`, `LoginPage`, `RegisterPage`, `RecoveryPage`, `TermsPage`, `PrivacyPage`, `GuidePage({ category, question })`. Do NOT wrap in `<Layout>` (`App.tsx` wraps all routes in `<Layout>`).

## File: frontend/src/pages/Results.tsx
Depends on: frontend/src/api.ts, frontend/src/store.tsx, frontend/src/components.tsx
Covers: REQ-3, REQ-4, REQ-8.1

`ResultsPage({ fromCity, toCity, travelDate })` with filters, sorting, transfer plans and the quick-login dialog. Do NOT wrap in `<Layout>`. Hide region `Travel dates` while any picker in `SearchForm` is open so date buttons never duplicate.

## File: frontend/src/pages/Booking.tsx
Depends on: frontend/src/api.ts, frontend/src/store.tsx, frontend/src/components.tsx
Covers: REQ-8

`BookingPage({ trainId })` (loads train and passengers; renders after both loaded) and `PaymentPage({ orderId })`. Do NOT wrap in `<Layout>`.

## File: frontend/src/pages/Center.tsx
Depends on: frontend/src/api.ts, frontend/src/store.tsx, frontend/src/components.tsx
Covers: REQ-5, REQ-6, REQ-7

`CenterPage`, `OrdersPage({ tab })`, `InfoPage`, `SecurityPage`, `PasswordPage`, `MobilePage`, `PassengersPage`. Wrap in `<CenterShell>`, NEVER `<Layout>` (`App.tsx` already wraps in `<Layout>`).

## File: frontend/src/App.tsx
Depends on: frontend/src/store.tsx, frontend/src/components.tsx, frontend/src/pages/Public.tsx, frontend/src/pages/Results.tsx, frontend/src/pages/Booking.tsx, frontend/src/pages/Center.tsx
Covers: all

`App` = provider + Layout + route switch: `/results/:fromCity/:toCity/:travelDate`, `/guide/:category/:question`, `/guide/:category`, `/terms`, `/privacy`, `/login`, `/register`, `/recovery`, `/book/:trainId`, `/pay/:orderId`, `/center/orders/:orderTab`, `/center/info`, `/center/security/password`, `/center/security`, `/center/mobile`, `/center/passengers`, `/center`, `/`. Each page keyed by path.
