# Blueprint: keep

match: Keep personal note management

## Shared context

A Google-Keep-like personal notes app. No login. Backend: Express 5 + better-sqlite3 (synchronous API). Frontend: React 18 + Tailwind, client routing via the template's `router.tsx`, requests via the template's `http.ts`.

### Template files (already present, do not rewrite)

- `backend/src/server.ts` opens the database, runs `schema.sql`, calls `seed(db)` from `./seed.js`, calls `registerRoutes(app, db)` from `./routes.js`, then serves the built frontend.
- `frontend/src/router.tsx` exports `navigate(path)`, `useLocation()` → `{ path, search, hash }`, `matchRoute(pattern, path)` → params or null, and `Link` (an `<a href>` that navigates in-app).
- `frontend/src/http.ts` exports `get, post, put, patch, del` → `Promise<{ ok, status, data, error }>`.
- `frontend/src/main.tsx` renders `<App />` exported from `./App`.

### Data model

- `Label(id INTEGER PK AUTOINCREMENT, name TEXT UNIQUE NOT NULL, is_default INTEGER 0/1)`. Seed exactly one default label named `Reminders` (is_default = 1).
- `Note(id INTEGER PK AUTOINCREMENT, title TEXT, content TEXT, pinned INTEGER 0/1, color TEXT default 'Default', state TEXT one of 'active' | 'archived' | 'trashed' default 'active')`.
- `NoteLabel(note_id → Note ON DELETE CASCADE, label_id → Label ON DELETE CASCADE, PRIMARY KEY(note_id, label_id))`.
- `Setting(key TEXT PK, value INTEGER 0/1)`. Seed keys `addNewItemsToBottom` and `moveCheckedItemsToBottom` with value 0.

### API contract (all JSON)

- `GET /api/notes` → `{ notes: Note[] }`, newest first (id DESC), every state. `Note = { id, title, content, pinned: boolean, color: string, state, labels: string[] }` where labels are label names (default label first, then by id).
- `POST /api/notes` body `{ title, content, pinned, color, labels: string[] }` → 201 `{ note }`. Reject (400) only when both title and content are empty.
- `PATCH /api/notes/:id` body with any of `{ title, content, pinned, color, state, labels }` → `{ note }`; 404 when missing. `labels` replaces the whole label set by name.
- `DELETE /api/trash` → deletes every note with state 'trashed' → `{ removed }`.
- `GET /api/labels` → `{ labels: { id, name, isDefault }[] }` (default first, then id).
- `POST /api/labels` `{ name }` → 201 `{ label }`; 400 empty, 409 duplicate.
- `PATCH /api/labels/:id` `{ name }` → rename; 403 for the default label.
- `DELETE /api/labels/:id` → delete label (memberships cascade, notes stay); 403 for the default label.
- `GET /api/settings` → `{ settings: { addNewItemsToBottom: boolean, moveCheckedItemsToBottom: boolean } }`; `PUT /api/settings` same shape → returns saved settings.

### Routes (URL path is the view; a reload must keep the view)

- `/` Notes view, `/label/:name` notes with that label (Reminders included), `/archive`, `/trash`.

### Accessibility contract used by the acceptance tests (exact names, case-sensitive)

- Header: button `Toggle sidebar` with `aria-expanded`; searchbox `<input type="search" aria-label="Search">`; button `Settings menu`; layout button named `List view` (grid mode) or `Grid view` (list mode).
- Sidebar: `<nav aria-label="Sidebar">` containing buttons named `Notes`, one button per label named exactly the label name (Reminders first), `Edit Labels`, `Archived`, `Trash`. The selected one has `aria-current="true"`; others omit `aria-current`. Every sidebar button has `aria-label` equal to its name so the name survives collapse; the visible text lives in a `<span>` that is NOT rendered when collapsed.
- `Take a note` button on the Notes and label views.
- Notes view: `<section role="region" aria-label="Notes" aria-describedby="layout-description">` with a visually hidden `<span id="layout-description">` whose text is `Grid view` or `List view`. Inside it two regions `Pinned notes` and `Other notes`, each always rendered with a visible heading (Pinned / Others) even when empty.
- Archive view: region `Archived notes`. Trash view: button `Empty Trash` and region `Deleted notes`. Both regions always render a visible heading.
- Each note card: `<div role="region" aria-label={title}>` containing the visible title and content text, label chips as plain `<span>` text (not buttons), and action buttons (always visible, not only on hover):
  - `Open {title}` (active notes only): a transparent button covering the whole card underneath the text; the text layer has `pointer-events: none` so clicks reach the button. Never put the title/content inside the button (regions inside a button disappear from the accessibility tree).
  - `Pin {title}` / `Unpin {title}` with `aria-pressed` false / true (active notes).
  - `Background color {title}` (no color) or `Background color {title}: {ColorName}` (colored); opens the palette.
  - `Archive {title}` (active) or `Unarchive {title}` (archived view).
  - `More options {title}` opening `role="menu"` with `<button role="menuitem">` items `Delete Note` and `Change labels`.
  - Trash view cards show only a `Restore {title}` button.
- Palette: buttons named by color: `Default, Coral, Peach, Sand, Light green, Sage, Fog, Storm, Dusk, Blossom, Clay, Chalk`. Only one palette is open at a time. `Light green` background is `#e2f6d3` and must be the card's own background color (inline style), covering the card.
- Note editor: `role="dialog" aria-label="Note editor"` with textbox `Title` (`<input aria-label="Title">`), textbox `Content` (`<textarea aria-label="Content">`), buttons `Pin note` (aria-pressed), `Background color`, `Change labels`, `Close`.
- Note labels chooser: `role="dialog" aria-label="Note labels"` with one checkbox per label named by the label (`<label><input type="checkbox">{name}</label>`) and button `Done`.
- Label manager: `role="dialog" aria-label="Edit Labels"`, textbox `New label`, button `Create label`, and for each non-default label: textbox `Label name {name}` (value = name), buttons `Save label {name}` and `Delete label {name}`; button `Done`.
- Notifications: `role="status" aria-label={message}`. After delete: message `Note deleted` with buttons `Undo` and `Dismiss notification`. After archive: `Note archived` with `Undo` and `Dismiss notification`. After undo: `Action undone` with `Dismiss notification`. Render notifications inline in the page flow under Take a note, never `position: fixed` (a fixed toast covers note buttons).
- Search: typing filters active notes whose title or content contains the keyword (case-insensitive). Each match inside title and content is wrapped as `<span role="region" aria-label={"Highlight " + keyword}>matched text</span>` with a highlight background. Clicking the searchbox shows region `Suggested filters` with one button per label (named by label); choosing one filters active notes by that label and hides the suggestions.
- Settings: `Settings menu` opens `role="menu"` with menuitem `Settings`; that opens `role="dialog" aria-label="Settings"` with checkboxes `Add new items to the bottom` and `Move checked items to bottom`, buttons `Save` and `Cancel`.

### Coding rules

- Checkboxes use `defaultChecked` plus `onChange`, keyed so they re-mount when their dialog opens; never controlled `checked` without immediate local state.
- After every mutation, reload notes (and labels when they change) from the server; the server is the source of truth.
- All dialogs are plain fixed overlays rendered by `App`; closing one never navigates.
- Use Tailwind classes for a clean Keep-like look; appearance is not tested beyond the contract above.

## File: backend/src/schema.sql
Depends on: -
Covers: all

`CREATE TABLE IF NOT EXISTS` statements for Label, Note, NoteLabel, Setting exactly as in the data model, with CHECK constraints for the 0/1 columns and the state values, and ON DELETE CASCADE on both NoteLabel foreign keys.

## File: backend/src/seed.ts
Depends on: backend/src/schema.sql
Covers: REQ-1.1, REQ-3.2, REQ-5.1

```
import type Database from "better-sqlite3";
export function seed(db: Database.Database): void
  INSERT OR IGNORE Label(name='Reminders', is_default=1)
  INSERT OR IGNORE Setting('addNewItemsToBottom', 0), Setting('moveCheckedItemsToBottom', 0)
```

## File: backend/src/routes.ts
Depends on: backend/src/schema.sql
Covers: all

```
import type { Express } from "express"; import type Database from "better-sqlite3";
export function registerRoutes(app: Express, db: Database.Database): void

helper readNote(id) → Note with labels (SELECT name FROM NoteLabel JOIN Label ORDER BY is_default DESC, Label.id)
helper writeLabels(noteId, names) → if names is an array: delete memberships, insert one per existing label name
helper boolean conversion: pinned 0/1 ↔ boolean

GET /api/notes → all notes ORDER BY id DESC, mapped with readNote
POST /api/notes → validate title/content strings; insert in a transaction with writeLabels; 201 { note }
PATCH /api/notes/:id → 404 if missing; for each provided field update it (state must be active|archived|trashed); writeLabels if labels provided; { note }
DELETE /api/trash → DELETE FROM Note WHERE state='trashed'; { removed: changes }
GET /api/labels, POST /api/labels, PATCH /api/labels/:id, DELETE /api/labels/:id as in the contract (trim names)
GET /api/settings → rows to { key: value === 1 }
PUT /api/settings → upsert the two known keys when the body value is boolean; return settings
```

## File: frontend/src/api.ts
Depends on: -
Covers: all

Typed wrappers over the template `http.ts`: `Note`, `Label`, `Settings` types and functions `listNotes(), createNote(body), updateNote(id, patch), emptyTrash(), listLabels(), createLabel(name), renameLabel(id, name), deleteLabel(id), getSettings(), saveSettings(settings)`. Each returns the `Result` from `http.ts` (e.g. `listNotes()` → `get<{ notes: Note[] }>("/api/notes")`).

Also export `COLORS: Record<string, string>` = `{ Default: "#ffffff", Coral: "#faafa8", Peach: "#f39f76", Sand: "#fff8b8", "Light green": "#e2f6d3", Sage: "#b4ddd3", Fog: "#d4e4ed", Storm: "#aeccdc", Dusk: "#d3bfdb", Blossom: "#f6e2dd", Clay: "#e9e3d4", Chalk: "#efeff1" }`.

## File: frontend/src/components/Highlighted.tsx
Depends on: -
Covers: REQ-4.1

```
export function Highlighted({ text, keyword }: { text: string; keyword: string })
  if !keyword → return <>{text}</>
  split text at every case-insensitive occurrence of keyword (indexOf loop on lowercased strings)
  render plain parts as strings and each match as
    <span role="region" aria-label={`Highlight ${keyword}`} className="bg-amber-300 rounded-sm">{original matched slice}</span>
```

## File: frontend/src/components/Palette.tsx
Depends on: frontend/src/api.ts
Covers: REQ-2.7

```
export function Palette({ onPick }: { onPick: (color: string) => void })
  absolute popover (top-full, z-40, white, shadow, width ~232px, flex-wrap)
  for each [name, hex] of COLORS: <button type="button" aria-label={name} title={name} style={{ backgroundColor: hex }} className="h-8 w-8 rounded-full border" onClick={() => onPick(name)} />
```

## File: frontend/src/components/NoteCard.tsx
Depends on: frontend/src/api.ts, frontend/src/components/Highlighted.tsx, frontend/src/components/Palette.tsx
Covers: REQ-2.1, REQ-2.3, REQ-2.4, REQ-2.6, REQ-2.7, REQ-2.8, REQ-2.9, REQ-4.1

```
type View = "notes" | "label" | "archive" | "trash"
export function NoteCard(props: {
  note: Note; view: View; keyword: string;
  menuOpen: boolean; paletteOpen: boolean;
  onOpen(): void; onTogglePin(): void; onTogglePalette(): void; onPickColor(color: string): void;
  onArchive(): void; onUnarchive(): void; onRestore(): void;
  onToggleMenu(): void; onDelete(): void; onChangeLabels(): void;
})
  const t = note.title; colorName = note.color && note.color !== "Default" ? note.color : ""
  <div role="region" aria-label={t} className="relative flex min-h-[7rem] flex-col rounded-lg border shadow-sm" style={{ backgroundColor: COLORS[note.color] ?? "#ffffff" }}>
    if view is notes or label:
      <button type="button" aria-label={`Open ${t}`} className="absolute inset-0 z-0 rounded-lg" onClick={onOpen} />
    <div className="pointer-events-none relative z-10 flex flex-col gap-2 px-4 pt-3 pb-2">
      <h3 className="pr-8 font-medium break-words"><Highlighted text={t} keyword={keyword} /></h3>
      <p className="whitespace-pre-wrap break-words text-sm"><Highlighted text={note.content} keyword={keyword} /></p>
      if labels: <div className="flex flex-wrap gap-1">{labels.map(l => <span key={l} className="rounded-full bg-black/10 px-2 text-xs">{l}</span>)}</div>
    </div>
    if view is notes or label:
      <button type="button" aria-label={`${note.pinned ? "Unpin" : "Pin"} ${t}`} aria-pressed={note.pinned} className="absolute right-2 top-2 z-20" onClick={onTogglePin}>📌</button>
    <div className="relative z-20 flex items-center gap-1 px-2 pb-2">
      if view === "trash": <button aria-label={`Restore ${t}`} onClick={onRestore}>↺</button>
      else:
        <div className="relative">
          <button aria-label={colorName ? `Background color ${t}: ${colorName}` : `Background color ${t}`} aria-expanded={paletteOpen} onClick={onTogglePalette}>🎨</button>
          {paletteOpen && <Palette onPick={onPickColor} />}
        </div>
        view === "archive" ? <button aria-label={`Unarchive ${t}`} onClick={onUnarchive}>⇪</button>
                           : <button aria-label={`Archive ${t}`} onClick={onArchive}>⇩</button>
        <div className="relative">
          <button aria-label={`More options ${t}`} aria-haspopup="menu" aria-expanded={menuOpen} onClick={onToggleMenu}>⋮</button>
          {menuOpen && <div role="menu" className="absolute left-0 top-full z-40 w-44 bg-white shadow">
              <button type="button" role="menuitem" onClick={onDelete}>Delete Note</button>
              <button type="button" role="menuitem" onClick={onChangeLabels}>Change labels</button></div>}
        </div>
    </div>
  </div>
All buttons are type="button". Icons are aria-hidden emoji or SVG; the accessible name comes from aria-label.
```

## File: frontend/src/components/NoteEditor.tsx
Depends on: frontend/src/api.ts, frontend/src/components/Palette.tsx
Covers: REQ-2.2, REQ-2.3, REQ-2.7, REQ-2.8, REQ-2.9

```
export type Draft = { id: number | null; title: string; content: string; pinned: boolean; color: string; labels: string[] }
export function NoteEditor({ draft, onChange, onOpenLabels, onClose }: {
  draft: Draft; onChange(patch: Partial<Draft>): void; onOpenLabels(): void; onClose(): void })
  local state paletteOpen
  fixed overlay (inset-0, z-50, bg-black/40, flex items-start justify-center pt-24)
  <div role="dialog" aria-modal="true" aria-label="Note editor" className="w-full max-w-xl rounded-lg shadow-xl" style={{ backgroundColor: COLORS[draft.color] ?? "#fff" }}>
    <input aria-label="Title" placeholder="Title" value={draft.title} onChange={e => onChange({ title: e.target.value })} />
    <button type="button" aria-label="Pin note" aria-pressed={draft.pinned} onClick={() => onChange({ pinned: !draft.pinned })}>📌</button>
    <textarea aria-label="Content" placeholder="Take a note..." rows={5} value={draft.content} onChange={e => onChange({ content: e.target.value })} />
    label chips for draft.labels (plain spans)
    toolbar:
      <div className="relative"><button aria-label="Background color" onClick={() => setPaletteOpen(!paletteOpen)}>🎨</button>
        {paletteOpen && <Palette onPick={c => { onChange({ color: c }); setPaletteOpen(false); }} />}</div>
      <button aria-label="Change labels" onClick={onOpenLabels}>🏷</button>
      <button type="button" onClick={onClose}>Close</button>   (visible text "Close", no aria-label)
```

## File: frontend/src/components/NoteLabelsDialog.tsx
Depends on: frontend/src/api.ts
Covers: REQ-2.8

```
export function NoteLabelsDialog({ labels, selected, onDone }: { labels: Label[]; selected: string[]; onDone(selection: string[]): void })
  local state picked = useState(selected) (initialised once; the dialog mounts fresh each time it opens)
  fixed overlay z-[60]
  <div role="dialog" aria-modal="true" aria-label="Note labels">
    heading "Label note"
    for each label: <label><input type="checkbox" defaultChecked={selected.includes(label.name)}
        onChange={e => setPicked(prev => e.target.checked ? [...prev.filter(n => n !== label.name), label.name] : prev.filter(n => n !== label.name))} />{label.name}</label>
    <button type="button" onClick={() => onDone(picked)}>Done</button>
```

## File: frontend/src/components/LabelManager.tsx
Depends on: frontend/src/api.ts
Covers: REQ-3.1, REQ-3.3

```
export function LabelManager({ labels, onChanged, onDone }: { labels: Label[]; onChanged(): Promise<void>; onDone(): void })
  local state newName = "", drafts: Record<number, string> = {}
  fixed overlay z-[60]; <div role="dialog" aria-modal="true" aria-label="Edit Labels">
    <input aria-label="New label" placeholder="Create new label" value={newName} onChange=... />
    <button aria-label="Create label" onClick={async () => { if !newName.trim() return; r = await createLabel(newName.trim()); if r.ok { setNewName(""); await onChanged(); } }}>✓</button>
    for each label where !isDefault (key = `${id}:${name}` so it re-mounts after rename):
      <button aria-label={`Delete label ${name}`} onClick={async () => { await deleteLabel(id); await onChanged(); }}>🗑</button>
      <input aria-label={`Label name ${name}`} defaultValue={name} onChange={e => drafts[id] = e.target.value (state update)} />
      <button aria-label={`Save label ${name}`} onClick={async () => { const v = (drafts[id] ?? name).trim(); if v && v !== name { await renameLabel(id, v); await onChanged(); } }}>✎</button>
    <button type="button" onClick={onDone}>Done</button>
```

## File: frontend/src/components/SettingsDialog.tsx
Depends on: frontend/src/api.ts
Covers: REQ-5.1

```
export function SettingsDialog({ initial, onSave, onCancel }: { initial: Settings; onSave(s: Settings): void; onCancel(): void })
  local draft = useState({ ...initial })
  fixed overlay; <div role="dialog" aria-modal="true" aria-label="Settings">
    heading "Settings"
    <label><span>Add new items to the bottom</span><input type="checkbox" aria-label="Add new items to the bottom" defaultChecked={initial.addNewItemsToBottom} onChange={e => setDraft(d => ({ ...d, addNewItemsToBottom: e.target.checked }))} /></label>
    same for "Move checked items to bottom" / moveCheckedItemsToBottom
    <button type="button" onClick={onCancel}>Cancel</button>
    <button type="button" onClick={() => onSave(draft)}>Save</button>
```

## File: frontend/src/App.tsx
Depends on: frontend/src/api.ts, frontend/src/components/NoteCard.tsx, frontend/src/components/NoteEditor.tsx, frontend/src/components/NoteLabelsDialog.tsx, frontend/src/components/LabelManager.tsx, frontend/src/components/SettingsDialog.tsx
Covers: all

Exports `App`. Owns all state and renders the whole page (header, sidebar, main, dialogs).

```
const { path } = useLocation()
view: path === "/archive" → "archive"; path === "/trash" → "trash"; matchRoute("/label/:name", path) → "label" (labelName = params.name); else "notes"

state: notes: Note[] = [], labels: Label[] = [], expanded = true, layout: "grid" | "list" = "grid",
  search = "", searchFocused = false, searchLabel = "",
  notice: { text: string; undo: null | { id: number } } | null = null,
  menuNote: number | null, paletteNote: number | null,
  draft: Draft | null (editor open when non-null), chooser: null | { target: "editor" | number; selected: string[] },
  managerOpen = false, settingsMenu = false, settings: Settings | null (dialog open when non-null), settingsKey = 0

refresh = async () => { const r = await listNotes(); if (r.ok) setNotes(r.data.notes); }
refreshLabels = async () => { const r = await listLabels(); if (r.ok) setLabels(r.data.labels); }
useEffect(() => { refresh(); refreshLabels(); }, [])
closePopovers = () => { setMenuNote(null); setPaletteNote(null); setSettingsMenu(false); }
go(to) = { closePopovers(); setSearch(""); setSearchLabel(""); setSearchFocused(false); navigate(to); }

visible notes:
  active = notes.filter(state === "active")
  archive → notes with state "archived"; trash → state "trashed"; label → active with labels.includes(labelName); notes → active
  searching = view === "notes" && (search.trim() !== "" || searchLabel !== "")
  if searching: filter by (title or content includes search, case-insensitive) and (searchLabel ? labels.includes(searchLabel) : true)
  keyword = searching ? search.trim() : ""

actions (each awaits the request, then refresh()):
  togglePin(n) → updateNote(n.id, { pinned: !n.pinned })
  pickColor(n, color) → setPaletteNote(null); updateNote(n.id, { color })
  archive(n) → closePopovers(); updateNote(n.id, { state: "archived" }); setNotice({ text: "Note archived", undo: { id: n.id } })
  unarchive(n) → updateNote(n.id, { state: "active" })
  remove(n) → setMenuNote(null); updateNote(n.id, { state: "trashed" }); setNotice({ text: "Note deleted", undo: { id: n.id } })
  restore(n) → updateNote(n.id, { state: "active" })
  undo() → updateNote(notice.undo.id, { state: "active" }); setNotice({ text: "Action undone", undo: null })
  dismiss() → setNotice(null)
  emptyTrash() → emptyTrash(); refresh()
  openNote(n) → closePopovers(); setDraft({ id: n.id, title: n.title, content: n.content, pinned: n.pinned, color: n.color, labels: n.labels })
  takeNote() → closePopovers(); setDraft({ id: null, title: "", content: "", pinned: false, color: "Default", labels: [] })
  closeEditor() → const d = draft; if d.id → updateNote(d.id, { title, content, pinned, color, labels }); else if title.trim() || content.trim() → createNote(d); setDraft(null); refresh()
  chooser Done(selection) → if target === "editor" setDraft({ ...draft, labels: selection }) else updateNote(target, { labels: selection }); setChooser(null)
  openSettings() → setSettingsMenu(false); r = await getSettings(); setSettingsKey(k + 1); setSettings(r.data.settings)
  saveSettings(s) → await saveSettings(s); setSettings(null)

render:
<div className="min-h-screen bg-white text-slate-800">
  <header className="sticky top-0 z-30 flex h-16 items-center gap-3 border-b bg-white px-3">
    <button aria-label="Toggle sidebar" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>☰</button>
    logo text "Keep"
    <div className="relative max-w-3xl flex-1">
      <input type="search" aria-label="Search" placeholder="Search" value={search} onChange={e => setSearch(e.target.value)} onClick={() => setSearchFocused(true)} />
      {searchFocused && <section role="region" aria-label="Suggested filters" className="absolute left-0 right-0 top-full z-40 bg-white shadow p-4">
          {labels.map(l => <button key={l.id} aria-label={l.name} onClick={() => { setSearchLabel(l.name); setSearchFocused(false); }}>{l.name}</button>)}</section>}
    </div>
    <button aria-label={layout === "list" ? "Grid view" : "List view"} onClick={() => setLayout(layout === "list" ? "grid" : "list")}>▦</button>
    <div className="relative"><button aria-label="Settings menu" aria-haspopup="menu" aria-expanded={settingsMenu} onClick={() => setSettingsMenu(!settingsMenu)}>⚙</button>
      {settingsMenu && <div role="menu" className="absolute right-0 top-full z-40 bg-white shadow"><button role="menuitem" onClick={openSettings}>Settings</button></div>}</div>
  </header>
  <div className="flex">
    <nav aria-label="Sidebar" className={expanded ? "w-72" : "w-20"}>
      NavButton(name, current, onClick) = <button type="button" aria-label={name} aria-current={current ? "true" : undefined}>{icon}{expanded && <span>{name}</span>}</button>
      Notes (current: view === "notes" && !searching) → go("/")
      each label (current: view === "label" && labelName === l.name) → go(`/label/${encodeURIComponent(l.name)}`)
      Edit Labels (never current) → closePopovers(); setManagerOpen(true)
      Archived (current: view === "archive") → go("/archive")
      Trash (current: view === "trash") → go("/trash")
    </nav>
    <main className="min-w-0 flex-1 px-6 pb-16 pt-6">
      if view is notes or label: <button type="button" onClick={takeNote}>Take a note</button>
      if notice: <div role="status" aria-label={notice.text} className="mt-4 flex items-center gap-4 rounded bg-slate-800 px-4 py-3 text-white">
           <span>{notice.text}</span>{notice.undo && <button onClick={undo}>Undo</button>}<button aria-label="Dismiss notification" onClick={dismiss}>✕</button></div>
      grid class = layout === "list" ? "mx-auto flex max-w-2xl flex-col gap-3" : "grid gap-4 [grid-template-columns:repeat(auto-fill,minmax(15rem,1fr))]"
      card(n) = <NoteCard key={n.id} note={n} view={view} keyword={keyword} menuOpen={menuNote === n.id} paletteOpen={paletteNote === n.id} ...handlers />
        onToggleMenu → setPaletteNote(null); setMenuNote(menuNote === n.id ? null : n.id)
        onTogglePalette → setMenuNote(null); setPaletteNote(paletteNote === n.id ? null : n.id)
        onChangeLabels → setMenuNote(null); setChooser({ target: n.id, selected: n.labels })
      if view is notes or label:
        <section role="region" aria-label="Notes" aria-describedby="layout-description">
          <span id="layout-description" className="sr-only">{layout === "list" ? "List view" : "Grid view"}</span>
          <section role="region" aria-label="Pinned notes"><h2>Pinned</h2><div className={gridClass}>{shown.filter(pinned).map(card)}</div></section>
          <section role="region" aria-label="Other notes"><h2>Others</h2><div className={gridClass}>{shown.filter(!pinned).map(card)}</div></section>
        </section>
      if archive: <section role="region" aria-label="Archived notes"><h2>Archive</h2>{grid of cards}</section>
      if trash: <p>Notes in Trash are deleted after 7 days.</p><button type="button" onClick={emptyTrash}>Empty Trash</button>
                <section role="region" aria-label="Deleted notes"><h2>Trash</h2>{grid of cards}</section>
    </main>
  </div>
  {draft && <NoteEditor draft={draft} onChange={p => setDraft({ ...draft, ...p })} onOpenLabels={() => setChooser({ target: "editor", selected: draft.labels })} onClose={closeEditor} />}
  {chooser && <NoteLabelsDialog labels={labels} selected={chooser.selected} onDone={doneChooser} />}
  {managerOpen && <LabelManager labels={labels} onChanged={async () => { await refreshLabels(); await refresh(); }} onDone={() => setManagerOpen(false)} />}
  {settings && <SettingsDialog key={settingsKey} initial={settings} onSave={save} onCancel={() => setSettings(null)} />}
</div>
```
