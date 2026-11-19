# Blueprint: bookstack

match: BookStack knowledge base

## Shared context

A BookStack-like knowledge base: shelves contain books; books contain chapters and pages; logged-in users get drafts, recently viewed items and favorites. Content browsing and editing work while logged out.

### Data model (`backend/src/schema.sql`)

- `User(id PK, name, email UNIQUE, password_hash)`
- `Session(token PK, user_id → User CASCADE)`
- `Counter(name PK, value INTEGER)` — a monotonic sequence used for recency ordering (never use clock time for ordering; the evaluator clock is fixed).
- `Shelf(id PK, name, description DEFAULT '', tags DEFAULT '', bootstrap INTEGER DEFAULT 0, updated_seq INTEGER DEFAULT 0)`
- `Book(id PK, name, description DEFAULT '', tags DEFAULT '', updated_seq INTEGER DEFAULT 0)`
- `ShelfBook(shelf_id → Shelf CASCADE, book_id → Book CASCADE, PRIMARY KEY(shelf_id, book_id))`
- `Chapter(id PK, book_id → Book CASCADE, name, description DEFAULT '', updated_seq)`
- `Page(id PK, book_id → Book CASCADE, chapter_id → Chapter ON DELETE SET NULL nullable, title, body DEFAULT '', draft INTEGER 0/1, owner_id → User CASCADE nullable, updated_seq)`
- `View(user_id, item_type TEXT CHECK in ('shelf','book','chapter','page'), item_id, count, last_seq, PRIMARY KEY(user_id,item_type,item_id))`
- `Favorite(user_id, item_type, item_id, seq, PRIMARY KEY(user_id,item_type,item_id))`

### Seed

- User `BookStack User`, email `bookstack_user@example.com`, password `Password123!`.
- Shelf `Benchmark Bootstrap Shelf`, description `Entry shelf for the New Shelf creation action.`, no tags, no books, `bootstrap = 1` (cannot be edited or deleted; it hosts the `New Shelf` action).

### Session

Cookie `bookstack_session=<token>`. `currentUser(req)` → `{ id, name, email } | undefined`. Login with `remember: true` adds `Max-Age=2592000`.

### API contract

- `GET /api/session` → `{ user | null }`; `POST /api/session` `{ email, password, remember }` → `{ user }` + cookie, 401 `{ error: "These credentials do not match our records." }`; `DELETE /api/session`.
- `GET /api/dashboard` → `{ user, drafts, viewed, favorites, recentPages }`. Items are `{ type, id, name }` (pages use their title as name). `recentPages`: published pages by `updated_seq` DESC, at most 5 (returned also when logged out). Logged in: `drafts` = the user's draft pages newest first (6), `viewed` = View rows by `last_seq` DESC (10), `favorites` = the user's favorites ordered by view count DESC then favorite `seq` DESC (4). Skip items whose target no longer exists.
- `GET /api/favorites` → `{ favorites: items }`; `PUT /api/favorites/:type/:id` `{ favorite: boolean }` → `{ favorite }` (401 when logged out).
- Shelves: `GET /api/shelves` → `{ shelves }` (bootstrap first, then name); `POST /api/shelves` `{ name, description, tags }` → 201 `{ shelf: { id, name } }`, 422 `{ error: "The name field is required." }` when name empty; `GET /api/shelves/:id?record=1` → `{ shelf: { id, name, description, tags, bootstrap, books: {id,name}[], favorite } }` (record=1 records a View for a logged-in user); `PATCH /api/shelves/:id` same fields (403 for bootstrap); `DELETE /api/shelves/:id` (403 for bootstrap; also deletes its View/Favorite rows).
- Books: `GET /api/books` → `{ books }` by name; `POST /api/books` `{ name, description, tags, shelfId? }` → 201 `{ book: { id, name } }` (adds ShelfBook when shelfId given); `GET /api/books/:id?record=1` → `{ book: { id, name, description, tags, shelves: {id,name}[], chapters: {id,name}[], pages: {id,title,draft:boolean}[], favorite } }` where pages are published pages plus the current user's own drafts (ordered by id); `PATCH /api/books/:id`; `DELETE /api/books/:id`.
- Chapters: `POST /api/books/:id/chapters` `{ name, description }` → 201 `{ chapter }`; `GET /api/chapters/:id?record=1` → `{ chapter: { id, name, description, bookId, bookName, pages, favorite } }`.
- Pages: `POST /api/books/:id/pages` `{ title, body, draft, chapterId? }` → 201 `{ page: { id } }` (draft requires login, owner = user); `GET /api/pages/:id?record=1` → `{ page: { id, title, body, draft, bookId, bookName, chapterId, chapterName, favorite } }` (a draft is visible only to its owner; never record views of drafts); `PATCH /api/pages/:id` `{ title, body, draft? }` (draft:false publishes); `DELETE /api/pages/:id` → `{ bookId }`.
- Every create/update sets `updated_seq` to the next Counter value.

### Routes and accessibility contract (exact names)

Header on every page: a `<nav aria-label="Main">` that contains links `Shelves` (`/shelves`) and `Books` (`/books`), and, when logged out, link `Login` (`/login`); when logged in it shows link `My Favorites` instead of Login. Outside the nav: a search `<input type="search" aria-label="Search">`; when logged in the user's name text `BookStack User` (exactly once on the page) and a `Logout` button. The site logo links to `/` with `aria-label="BookStack home"` and must not contain the words Shelves/Books. Breadcrumbs are plain `div`s with links, never `nav`.

Lists of items are `<section role="region" aria-label="...">` with a visible `<h2>` of the same text and one `<Link>` per item whose text is only the item name.

| Route | Page |
| --- | --- |
| `/` | Logged out: heading "Welcome to the knowledge base" + region `Recently Updated Pages`. Logged in: regions `My Recent Drafts` (draft links go to `/pages/:id/edit`), `My Recently Viewed`, `My Most Viewed Favorites` (+ link `View All Favorites` → `/favorites`), `Recently Updated Pages`. Item links: shelf → `/shelves/:id`, book → `/books/:id`, chapter → `/chapters/:id`, page → `/pages/:id`. |
| `/login` | Heading `Log In`; `<label>`-associated inputs `Email`, `Password`; checkbox `Remember Me` (unchecked); submit button `Login`; error in `role="alert"`. Success → navigate `/`. |
| `/shelves` | h1 `Shelves`; region `Shelf list`. |
| `/shelves/new` | Metadata form (title "Create New Shelf"): labels `Name`, `Description` (textarea), `Tags`; buttons `Cancel` (→ `/shelves`) and `Save Shelf` (create → `/shelves`). |
| `/shelves/:id` | h1 shelf name; description paragraph; tags as `#tag` chips; region `Book list` of the shelf's books; side action buttons: `New Shelf` (→ `/shelves/new`), `Create New Book` (→ `/shelves/:id/create-book`), and for non-bootstrap shelves `Edit` (→ `/shelves/:id/edit`) and `Delete`; `Favorite`/`Unfavorite` toggle when logged in. `Delete` reveals an inline confirmation with buttons `Cancel` (hides it) and `Confirm Delete` (delete → `/shelves`). |
| `/shelves/:id/edit` | Metadata form prefilled; `Cancel` → shelf page; `Save Shelf` → update → shelf page. |
| `/shelves/:id/create-book` | Book metadata form; `Cancel` → shelf page; `Save Book` → create with shelfId → `/books/:newId`. |
| `/books` | h1 `Books`; region `Book list`; button `Create New Book` (→ `/books/new`). |
| `/books/new` | Book metadata form; `Cancel` → `/books`; `Save Book` → `/books/:newId`. |
| `/books/:id` | If the book is on a shelf: a breadcrumb `div` with a link to the first shelf (text = shelf name). h1 book name; description; tags; regions `Chapter list` (links → `/chapters/:id`) and `Page list` (published pages → `/pages/:id`, own drafts → `/pages/:id/edit`); action buttons `New Page` (→ `/books/:id/create-page`), `New Chapter` (→ `/books/:id/create-chapter`), `Edit` (→ `/books/:id/edit`), `Delete` (inline confirm with `Cancel` / `Confirm Delete` → delete → `/books`), `Favorite`/`Unfavorite` when logged in. |
| `/books/:id/edit` | Metadata form prefilled; `Cancel`/`Save Book` → book page. |
| `/books/:id/create-chapter` | Labels `Name`, `Description` only; `Cancel`; `Save Chapter` → create → book page. |
| `/books/:id/create-page` | Page editor (below), new page. Save Page → create published → book page; Save Draft (only when logged in) → create draft → book page; Cancel → book page. |
| `/chapters/:id` | Link to the book; h1 chapter name; description; region `Page list`; `Favorite` toggle when logged in. |
| `/pages/:id` | Links to book (and chapter); h1 page title; body (`whitespace-pre-wrap`); buttons `Edit` (→ `/pages/:id/edit`) and Favorite toggle. |
| `/pages/:id/edit` | Page editor prefilled. For a draft: text "Editing draft" and button `Delete Draft` revealing inline confirm `Cancel` / `Confirm Delete` → delete → `/books/:bookId`. Save Page → PATCH draft:false → `/pages/:id`; Save Draft → PATCH → `/books/:bookId`; Cancel → page view (or book for drafts). |
| `/favorites` | h1 `My Favorites`; region `Favorites`. |

Page editor: `<input aria-label="Page title" placeholder="Page title">`, `<textarea aria-label="Page content" placeholder="Write your page content here...">`, buttons `Cancel`, `Save Draft` (only when logged in), `Save Page`.

Favorite toggle: one button with `aria-pressed={favorite}`, text `Favorite` when not favorited and `Unfavorite` when favorited.

Detail pages call the GET endpoint with `?record=1` (so a logged-in visit is recorded); edit pages call it without.

## File: backend/src/schema.sql
Depends on: -
Covers: all

All tables of the data model with `CREATE TABLE IF NOT EXISTS`, foreign keys and the CHECK constraints listed.

## File: backend/src/auth.ts
Depends on: backend/src/schema.sql
Covers: REQ-2, REQ-3, REQ-6, REQ-7, REQ-8

```
export const COOKIE = "bookstack_session"
export function hashPassword(password): string            // salt:hash with scrypt
export function verifyPassword(password, stored): boolean
export function sessionToken(req): string | undefined      // parse req.headers.cookie
export function currentUser(db, req): { id, name, email } | undefined   // join Session→User by token
```

## File: backend/src/seed.ts
Depends on: backend/src/schema.sql, backend/src/auth.ts
Covers: REQ-2, REQ-4

```
export function seed(db): void
  if no User with email bookstack_user@example.com: insert (name "BookStack User", hashPassword("Password123!"))
  if no Shelf with bootstrap = 1: insert ("Benchmark Bootstrap Shelf", "Entry shelf for the New Shelf creation action.", tags '', bootstrap 1)
```

## File: backend/src/routes.ts
Depends on: backend/src/schema.sql, backend/src/auth.ts
Covers: all

```
export function registerRoutes(app, db): void
helpers:
  nextSeq() → upsert Counter 'seq' value+1, return it
  text(v) → typeof v === "string" ? v : ""
  isFavorite(user, type, id), recordView(user, type, id) (upsert count+1, last_seq = nextSeq())
  itemName(type, id) → Shelf.name / Book.name / Chapter.name / Page.title
  visiblePages(user, column 'book_id'|'chapter_id', id) → id, title, draft(bool) where draft=0 OR owner_id=user.id, ORDER BY id
Implement every endpoint of the API contract exactly (statuses, shapes, messages).
Login: lookup by lower(email); on success create Session token (randomBytes(24) hex) and set cookie.
Book DELETE also deletes Favorite/View rows of the book, its chapters and pages.
Dashboard: as in the contract; map rows to { type, id, name } and drop missing targets.
```

## File: frontend/src/api.ts
Depends on: -
Covers: all

Typed wrappers over `http.ts` for every endpoint (e.g. `getShelf(id, record = false)` → `get("/api/shelves/" + id + (record ? "?record=1" : ""))`, `createBook({ name, description, tags, shelfId })`, `setFavorite(type, id, favorite)`, `login(email, password, remember)` …). Export types `User, Item, Shelf, Book, Chapter, PageItem, Dashboard`.

## File: frontend/src/session.tsx
Depends on: frontend/src/api.ts
Covers: REQ-2, REQ-3

```
SessionContext with { user: User | null; loaded: boolean; refresh(): Promise<void>; setUser(u) }
export function SessionProvider({ children }) → loads GET /api/session once on mount
export function useSession()
```

## File: frontend/src/components.tsx
Depends on: frontend/src/api.ts, frontend/src/session.tsx
Covers: all

```
export function Layout({ children }) — header (logo link "/" aria-label "BookStack home", search input aria-label "Search",
  <nav aria-label="Main"> with Link "Shelves", Link "Books", and Link "Login" when logged out / Link "My Favorites" when logged in,
  when logged in: <span>{user.name}</span> and button "Logout" (DELETE session → setUser(null) → navigate("/"))), then <main>{children}</main>
export function EntryList({ name, items, empty, hrefOf }) — <section role="region" aria-label={name}><h2>{name}</h2> list of <Link href={hrefOf(item)}>{item.name}</Link>; empty message when none
export function Tags({ value }) — comma separated → "#tag" chips
export function FavoriteButton({ type, id, favorite, onChanged }) — only when logged in; <button aria-pressed={favorite}>{favorite ? "Unfavorite" : "Favorite"}</button>; PUT then onChanged()
export function ConfirmDelete({ onCancel, onConfirm, message }) — inline box with message, buttons "Cancel" and "Confirm Delete"
export function MetadataForm({ title, initial, tags = true, saveLabel, onSave(values), onCancel }) — local state; <label htmlFor> Name / Description (textarea) / Tags; buttons "Cancel" and saveLabel; shows error in role="alert"
export function PageEditor({ initial, draft, loggedIn, onSave(values, asDraft), onCancel, onDeleteDraft? }) — placeholders/aria-labels from the contract; when draft: "Editing draft" text and "Delete Draft" button with ConfirmDelete
```

## File: frontend/src/pages/Home.tsx
Depends on: frontend/src/api.ts, frontend/src/session.tsx, frontend/src/components.tsx
Covers: REQ-1, REQ-3, REQ-6.1, REQ-7, REQ-8.2, REQ-9

`export function HomePage()` — loads `/api/dashboard` whenever `user` changes; renders the logged-out or logged-in dashboard exactly as in the routes table.

## File: frontend/src/pages/Login.tsx
Depends on: frontend/src/api.ts, frontend/src/session.tsx, frontend/src/components.tsx
Covers: REQ-2

`export function LoginPage()` — form with Email, Password, Remember Me (unchecked), submit `Login`; on success `setUser(user)` then `navigate("/")`; on failure show the error in `role="alert"`.

## File: frontend/src/pages/Shelves.tsx
Depends on: frontend/src/api.ts, frontend/src/session.tsx, frontend/src/components.tsx
Covers: REQ-4, REQ-5.2, REQ-5.6, REQ-7, REQ-8

```
export function ShelvesPage()            // h1 "Shelves" + EntryList "Shelf list"
export function ShelfPage({ id })        // GET record=1; layout per routes table; confirm state for Delete
export function ShelfFormPage({ id? })   // new (id undefined) or edit (load first, then render MetadataForm with initial); Save Shelf / Cancel
export function ShelfBookFormPage({ shelfId })  // MetadataForm saveLabel "Save Book" → createBook({..., shelfId}) → navigate(`/books/${id}`)
```

## File: frontend/src/pages/Books.tsx
Depends on: frontend/src/api.ts, frontend/src/session.tsx, frontend/src/components.tsx
Covers: REQ-5, REQ-6.3, REQ-8

```
export function BooksPage()              // h1 "Books", EntryList "Book list", button "Create New Book"
export function BookPage({ id })         // breadcrumb link to first shelf, h1, description, Tags, EntryList "Chapter list", EntryList "Page list" (draft entries link to /pages/:id/edit), actions
export function BookFormPage({ id? })    // create (→ /books/:newId) or edit (→ /books/:id)
export function ChapterFormPage({ bookId })  // MetadataForm tags=false saveLabel "Save Chapter" → /books/:bookId
export function ChapterPage({ id })
```

## File: frontend/src/pages/Pages.tsx
Depends on: frontend/src/api.ts, frontend/src/session.tsx, frontend/src/components.tsx
Covers: REQ-6, REQ-9

```
export function PageCreatePage({ bookId })   // PageEditor; save → createPage → navigate(`/books/${bookId}`)
export function PageViewPage({ id })         // h1 title, body, Edit button, FavoriteButton
export function PageEditPage({ id })         // load page, then PageEditor with initial values and draft flag
export function FavoritesPage()
```

## File: frontend/src/App.tsx
Depends on: frontend/src/session.tsx, frontend/src/components.tsx, frontend/src/pages/Home.tsx, frontend/src/pages/Login.tsx, frontend/src/pages/Shelves.tsx, frontend/src/pages/Books.tsx, frontend/src/pages/Pages.tsx
Covers: all

```
export function App() → <SessionProvider><Routes /></SessionProvider>
Routes: const { path } = useLocation(); try patterns in this order (more specific first):
  "/shelves/new", "/shelves/:id/edit", "/shelves/:id/create-book", "/shelves/:id", "/shelves",
  "/books/new", "/books/:id/edit", "/books/:id/create-chapter", "/books/:id/create-page", "/books/:id", "/books",
  "/chapters/:id", "/pages/:id/edit", "/pages/:id", "/login", "/favorites", "/"
render <Layout><Page key={path} ...params as numbers/strings /></Layout>; unknown path → "Page not found" heading.
```
