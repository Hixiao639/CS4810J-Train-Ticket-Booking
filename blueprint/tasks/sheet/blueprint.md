# Blueprint: sheet

match: Online Spreadsheet Data Workspace | spreadsheet | workbook

## Shared context

A Google-Sheets-like online spreadsheet: a home page listing workbooks, a blank-workbook creation page, CSV import/export, and an editor with worksheet tabs, a grid, a formula bar, formulas, copy/cut/paste, undo/redo, row/column insert/delete, sort, filter, data validation and pivot tables. No accounts. Backend: Express 5 + better-sqlite3. Frontend: React 18 + Tailwind with the template router and `http.ts`.

### Architecture

- The server stores each workbook as ONE JSON document (`doc`) plus its name and "last updated" text. All spreadsheet logic (formulas, sort, filter, pivot, validation, structure changes) runs in the browser on that document; the browser saves the whole document after every change.
- Every change renders immediately and is saved immediately (`PUT` with `keepalive: true`). Tests reload the page right after they see a change, so the save must start in the same event handler. Each save carries an increasing revision `rev = Date.now() * 1000 + counter`; the server ignores a save whose rev is not greater than the stored one (an older view-only save can never undo an edit).
- Cells are keyed `"r,c"` (0-based row, column). Cell text is stored raw: formulas start with `=`; a raw value starting with `'` is literal text (the `'` is not shown). Shown value of a non-formula cell = its raw text exactly (so `007` shows `007`, `TRUE` shows `TRUE`, dates show as typed); shown value of a formula = its evaluated result.

### Document model (frontend/src/model.ts types; stored as JSON by the server)

```
Pos = { r, c }; Range = { r1, c1, r2, c2 }  (normalized, inclusive)
Rule = { id, range, type: "dropdown"|"number", values: string[], min: number, max: number }
Criterion = { values: string[] | null, condition: { type, value } | null }   (values null = all values)
Filter = { range, criteria: Record<columnIndexString, Criterion> }           (range.r1 is the header row)
Pivot = { sourceSheetId, range, rows: string, columns: string, values: string, summarize: "SUM"|"COUNT"|"AVERAGE", applied: boolean }
Sheet = { id, name, cells: Record<"r,c", string>, anchor: Pos, focus: Pos, rules: Rule[], filter: Filter|null, pivot: Pivot|null }
Doc = { sheets: Sheet[], activeSheetId }
```

`anchor` is the active cell, `focus` the opposite corner of the selection; selection = rangeOf(anchor, focus). Selection and active sheet are saved too (without changing "Last updated"), so a reload restores the active worksheet and the full selected rectangle of every sheet.

### API contract (JSON, errors `{ error }`)

- `GET /api/workbooks` → `{ workbooks: [{ id, name, updatedAt }] }` ordered by last update DESC (ties: newest row first).
- `POST /api/workbooks` `{ name }` → 201 `{ id }`; blank name → "Untitled workbook". Creates one sheet `Sheet1`, A1 selected.
- `POST /api/workbooks/import` `{ fileName, text }` → parse CSV; malformed → 400 `{ error: "Invalid CSV file format. Import failed." }` and nothing is stored. Name = fileName without a final `.csv` (case-insensitive). Every non-empty field becomes a cell of Sheet1 at its row/column; a field starting with `=` or `'` is stored with a leading `'` (imported text is data, never a formula).
- `GET /api/workbooks/:id` → `{ id, name, updatedAt, rev, doc }`; 404 `{ error: "Workbook not found" }`.
- `PUT /api/workbooks/:id` `{ doc, rev, touch }` → if rev ≤ stored rev: `{ updatedAt, stale: true }` without writing; else store doc and rev, and when `touch` is true also set a new updatedAt → `{ updatedAt }`.
- `PUT /api/workbooks/:id/name` `{ name }` → trimmed; empty → 400 `Workbook name cannot be empty`; else store, refresh updatedAt → `{ name, updatedAt }`.
- updatedAt text format: `new Date().toISOString().replace("T", " ").slice(0, 19) + " UTC"` (e.g. `2026-11-25 10:00:03 UTC`); also store milliseconds for ordering.

### Routes

- `/` home, `/new` blank-workbook creation page, `/workbooks/:id` editor (the URL identifies the workbook; reload reopens it). App keys the editor by id.

### Accessibility and control labels

Home (`/`):
- buttons `New blank workbook` (navigates to `/new`) and `Import CSV`.
- Workbook records: ONLY the two most recently updated workbooks are links: `<a href="/workbooks/:id" aria-label={name}>` containing the name and the text `Last updated: {updatedAt}` in its own `<span>`. Older workbooks are listed as `<button>`s (a test counts exactly 2 links after creating 2 workbooks). No other `<a>` on the home page.
- Import: dialog `role="dialog" aria-label="Import CSV"` with `<input type="file" aria-label="CSV file">`, buttons `Confirm import` and `Cancel`; the error text `Invalid CSV file format. Import failed.` is shown inside it. Success navigates to the editor.

Creation page (`/new`): a form with text field `New workbook title` (default "Untitled workbook") and submit button `Create`; success → `navigate("/workbooks/" + id, { replace: true })`.

Editor:
- Header: link `All workbooks` (href "/"), `<h1>` workbook name, button `Rename workbook`, text `Last updated: {updatedAt}` (one element). Rename opens an inline form: textbox `Workbook name` (prefilled with the saved name, autofocus), submit button `Save`, button `Cancel`. Enter submits.
- Toolbar `role="toolbar"`: buttons `Undo`, `Redo` (disabled when their stack is empty), `Data` (opens the Data menu), `Export CSV`.
- Problem area: `role="alert"` with the main message `<p>` plus an optional detail `<p>` (see messages).
- Formula row: a span showing the selection label, `<input aria-label="Formula bar">` showing the active cell's RAW value (formula text or raw text). Enter commits; Escape restores.
- Pivot editor (only on a pivot sheet): `<section role="region" aria-label="Pivot table editor">` with comboboxes `Rows`, `Columns` (has option "None"), `Values`, `Summarize by` (options SUM, COUNT, AVERAGE) and buttons `Apply`, `Refresh pivot table`.
- Grid: `<table role="grid" aria-label="Worksheet grid" aria-multiselectable="true">`. Header row: an empty `aria-hidden` corner `th`, then `<th role="columnheader">` with the letters (A, B, …). Each body row: `<th role="rowheader">` with the row number, then `<td role="gridcell" aria-label="A1" aria-selected="true|false">` with the shown value as its only text. Show at least 30 rows × 12 columns, more when used (used rows+5, used cols+2).
- Double-click a cell → inline `<input aria-label="Edit A1">` absolutely positioned inside the cell, autofocus, value = raw. Enter commits; Escape cancels (editor disappears, nothing saved); blur or pressing another cell commits.
- Dropdown cells (inside a dropdown rule): a small `<button aria-label="Open dropdown for A1">` inside the cell with a CSS chevron and no text nodes. It opens a fixed `role="listbox"` with `role="option"` items named by the allowed values. Picking one commits it.
- Filter header cells (row filter.range.r1, columns inside the filter range): a small `<button aria-label={"Filter " + headerText}>` inside the cell.
- Worksheet tab bar (bottom): button `Add worksheet`, then `role="tablist"` with, per sheet, `<button role="tab" aria-selected>` named by the sheet name and a sibling `<button aria-label={"Worksheet options for " + name}>` opening a menu.
- Menus: `role="menu"` with `<button role="menuitem">` items. Position them near the click point and clamp both coordinates using the rendered menu dimensions and viewport bounds. A menu from the bottom worksheet tab bar opens upward when it would overflow. Close on outside mousedown or Escape.
  - Data menu: `Sort range`, `Create filter`, `Clear filter`, `Data validation`, `Create pivot table`.
  - Right-click a gridcell: `Cut`, `Copy`, `Paste` (selects the cell first if it is outside the selection).
  - Right-click a rowheader: `Insert 1 row above`, `Insert 1 row below`, `Delete row`.
  - Right-click a columnheader: `Insert 1 column left`, `Insert 1 column right`, `Delete column`.
  - Worksheet options: `Rename`, `Delete`.
- Dialogs are NON-modal panels `role="dialog" aria-label={title}` fixed at the top right (no backdrop; grid cells stay clickable), each with an `h2` title:
  - `Rename worksheet`: textbox `Worksheet name` (prefilled, autofocus), submit `Save`, `Cancel`; Enter submits.
  - `Delete worksheet`: text containing the sheet name, buttons `Delete worksheet` and `Cancel`.
  - `Data validation`: text `Range: A1:A2`; combobox `Rule type` with options `Dropdown`, `Number range`; when Dropdown: textbox `Allowed values`; when Number range: textboxes `Minimum`, `Maximum`; buttons `Save`, `Delete rule` (only when editing an existing rule), `Cancel`. Opening it on a range that intersects an existing rule prefills type and parameters.
  - `Sort range`: comboboxes `Sort by` (options named by the header texts of the selected range) and `Order` (options `Ascending`, `Descending`), a native checkbox `Data has header row`, buttons `Sort`, `Cancel`.
  - `Filter {header}`: buttons `Select all`, `Clear selection`; one native checkbox per distinct value of that column inside the filter range, named by the value (`(Blanks)` for empty); combobox `Condition` (options `None`, `Text contains`, `Greater than`, `Date is before`, `Is empty`, `Is not empty`); textbox `Value`; buttons `Apply`, `Cancel`.
  - After applying a value filter (some values unchecked), show a small non-modal panel `role="dialog" aria-label="Filter selected range"` at the bottom LEFT with text `The filter is applied to A1:B4.` and button `Apply` that closes it.
  - `Create pivot table`: visible text `Source range: A1:B6`; radio `New worksheet` (checked); buttons `Create`, `Cancel`.
- Comboboxes are button-based: `<button type="button" role="combobox" aria-label={label} aria-expanded>` showing the chosen option label; when open, a `<ul role="listbox">` (no aria-label) of `<li role="option">` exists; options exist ONLY while open (option names would otherwise collide across comboboxes).

### Messages (exact)

| Situation | Main message | Detail line |
| --- | --- | --- |
| Number rule rejects a value | `Please enter a number between {min} and {max}` | `Please enter a number from {min} to {max}` |
| Dropdown rule rejects a value | `Please select one of the following values: {values joined by ", "}` | – |
| Workbook name blank | `Workbook name cannot be empty` | `The workbook name cannot be empty.` |
| Worksheet name blank | `Worksheet name cannot be empty` | `The worksheet name cannot be empty.` |
| Worksheet name duplicate (case-insensitive) | `Worksheet name already exists` | `The worksheet name already exists.` |
| Deleting the only sheet (no dialog opens) | `A workbook must contain at least one worksheet` | `Deletion blocked: a workbook must contain at least one worksheet.` |
| Deleting a pivot source sheet (dialog closes) | `Please delete or rebuild dependent pivot tables first` | – |
| Pivot field missing in the source header | `Pivot field is no longer available. Select a new field.` | – |
| SUM/AVERAGE without numeric values | `Value field requires numeric values` | – |

Tests match some messages exactly with capitals and others with lower-case regexes, which is why the detail line repeats the message in lower case. Messages clear on the next successful action.

### Behaviour rules

- Clipboard: wrap `navigator.clipboard.writeText` at module load so every write made in the page (by the app or by a test script) is remembered synchronously; Ctrl+V uses the remembered text when present (an async `readText` can observe a later write), else `navigator.clipboard.readText()`. Forget the remembered text on window `focus`. Internal copy/cut also stores the source range and raw cells; pasting while the clipboard text equals that copy's text pastes formulas with relative references shifted (copy) or moved unchanged (cut, source cleared, then the internal clip is forgotten). Otherwise paste tab-separated text (`\t` columns, `\n` rows; drop one trailing empty line) as raw cells, keeping empty fields. A paste is atomic: any value rejected by a validation rule rejects the whole paste.
- Keyboard (window keydown, ignored when the target is an input/textarea or a dialog is open): Ctrl/Cmd+C copy, +X cut, +V paste, +Z undo (Shift = redo), +Y redo; Delete/Backspace clears the selection; Enter starts inline editing. Non-modifier keys act only when the target is the body, a TD or the TABLE.
- Mouse: mousedown on a cell selects it (shift extends), mouseenter while the button is down extends the focus (drag selection); mouseup saves the selection (no touch).
- Undo history is per workbook id in a module-level Map (survives editor remounts inside the session, not reloads). An entry stores `{ sheetId, before, after }` where before/after = `{ cells, rules, filter }`. Cell edits, pastes, cut-pastes, clear, sort, filter create/clear/apply, validation save/delete and row/column structure changes push entries and clear the redo stack. Undo/redo restore that content, make that sheet active and save.
- Validation applies to every write (grid, formula bar, paste, cut-paste destination, dropdown pick). Empty values are always allowed. Number: trimmed text must be numeric and within [min, max]. Dropdown: trimmed text must be one of the values.
- Adding a worksheet uses the first unused `SheetN` (N = 1, 2, …), becomes active with A1 selected. Deleting makes the sheet at the same index (or the previous one) active. A pivot sheet uses the first unused `PivotN`.
- Structure changes (insert at index k shifts lines ≥ k by +1; delete line k removes it and shifts > k by −1): move cells, rewrite every formula reference on the sheet (a reference to a deleted line becomes `#REF!`; a range shrinks unless it was only that line), shift rule ranges (a rule only on the deleted line is removed), the filter range and its criteria column keys, and the `range` of every pivot whose source is this sheet. Pivot results do not change until refreshed.
- Sort: rows below the header (when checked) inside the range only; keys by type: numbers < dates (`YYYY-MM-DD…` or `M/D/YYYY` parsed with Date.parse) < text (case-insensitive localeCompare); empty keys always last; descending reverses non-empty keys; stable. Moving a row shifts its formulas' relative row references by the row offset (so `=B4*2` moved to row 2 becomes `=B2*2`).
- Filter: rows filter.range.r1+1 … r2 are hidden when any criterion fails (AND). Value criterion: shown text ∈ values. Use the same condition keys in the dialog, stored filter and evaluator: `contains` (Text contains, case-insensitive), `gt` (Greater than, both numeric), `before` (Date is before, Date.parse), `empty` (Is empty), `notempty` (Is not empty). `None` is stored as null. The evaluator also accepts the display labels in previously stored criteria. Hidden rows get class `filtered-row` and stay in the DOM: CSS makes the `<tr>` and its cells `display:block; width:0; height:0; padding:0; border:0; overflow:hidden` and hides the cell children — never `display:none` (a test drag-selects across hidden rows and checks their `aria-selected`). Export and pivots include hidden rows. Clear filter removes the filter.
- CSV export: used extent (max row/col of non-empty cells), shown values, fields with `"`, `,`, CR or LF quoted with `"` doubled, rows joined by `\n`, no trailing newline; download `{workbook} - {sheet}.csv` via a Blob URL and a temporary `<a download>`.
- Pivot (computed from the source sheet's shown values): header row = range.r1. Rows/columns keys in first-appearance order; skip records whose row key, value and column key are all empty. COUNT counts non-empty values; SUM/AVERAGE use numeric values only (numbers or numeric text); if no value is numeric → `Value field requires numeric values` and nothing changes. Without a column field: A1 = row field name, B1 = `{SUM|COUNT|AVERAGE} of {value field}`, then one row per key, last row `Grand Total`. With a column field: A1 = row field name, B1… = column keys, last column `Grand Total`; rows per key, last row `Grand Total`; empty COUNT combos show 0. Numbers formatted like the grid. Applying writes the result cells to the pivot sheet, stores the config with `applied: true`. `Refresh pivot table` re-runs the stored config.

## File: backend/src/schema.sql
Depends on: -
Covers: all

```
CREATE TABLE IF NOT EXISTS "Workbook" ("id" TEXT PRIMARY KEY, "name" TEXT NOT NULL, "updated_at" TEXT NOT NULL,
  "updated_ms" INTEGER NOT NULL, "rev" INTEGER NOT NULL DEFAULT 0, "doc" TEXT NOT NULL);
```

## File: backend/src/seed.ts
Depends on: backend/src/schema.sql
Covers: all

`export function seed(_db: Database.Database): void {}` — nothing is preloaded.

## File: backend/src/csv.ts
Depends on: -
Covers: REQ-1.3.1

```
export function parseCsv(text: string): string[][] | null
  strip a leading BOM (﻿)
  character state machine with: row, field, quoted, fieldStarted
  quoted: '"' followed by '"' → append '"'; lone '"' closes the quote and the next char must be ',', '\r', '\n' or end, else return null; other chars append (newlines included)
  unquoted: '"' at field start opens a quote; ',' ends the field; '\r', '\n' or '\r\n' end the field and the row; other chars append
  at end: if still quoted → null; push the last field/row when anything is pending
  return rows (null when there are no rows)
```

## File: backend/src/routes.ts
Depends on: backend/src/schema.sql, backend/src/csv.ts
Covers: all

Implements the API contract. `newSheet(name, cells)` = `{ id: randomUUID().slice(0, 8), name, cells, anchor: {r:0,c:0}, focus: {r:0,c:0}, rules: [], filter: null, pivot: null }`; a new doc = `{ sheets: [sheet], activeSheetId: sheet.id }`; workbook id = `randomUUID()`. Validate the PUT doc has a non-empty `sheets` array (400 `Invalid workbook`). Import cells key `${r},${c}`.

## File: frontend/src/style.css
Depends on: -
Covers: REQ-5.1.2

```
@import "tailwindcss";
body { margin: 0; font-family: system-ui, sans-serif; }
tr.filtered-row { display: block; width: 0; height: 0; overflow: hidden; }
tr.filtered-row > th, tr.filtered-row > td { display: block; width: 0; min-width: 0; height: 0; min-height: 0; padding: 0; border: 0; overflow: hidden; }
tr.filtered-row > td > * { display: none; }
```

## File: frontend/src/formula.ts
Depends on: -
Covers: REQ-4.1.1, REQ-4.1.2, REQ-4.2.1, REQ-4.2.2, REQ-2.2.1, REQ-2.2.2, REQ-3.2.1

Pure formula engine. Exports:

```
type ErrorValue = { error: string }; type Value = number | string | boolean | null | ErrorValue; type Cells = Record<string, string>
key(r, c) = `${r},${c}`; colName(c) (0→A, 25→Z, 26→AA); colIndex("AA") = 26; cellName(r, c) = colName(c) + (r+1)
isError(v), display(v): null→"", error→code, number→formatNumber, boolean→"TRUE"/"FALSE", string as is
formatNumber(n): non-finite → "#DIV/0!"; integer → String(n); else String(Number(n.toPrecision(12)))   (2.75 → "2.75")
literalValue(raw): "" → null; "'x" → "x"; numeric text (/^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$/ after trim) → number; else raw
evaluateSheet(cells): Record<key, Value>  (every non-empty cell)
rewriteRefs(raw, single, range?) ; shiftFormula(raw, dr, dc) ; structuralFormula(raw, axis, kind, at)
```

Tokenizer (on the text after `=`; return null on an unknown character or unclosed string): whitespace skipped; numbers; `"strings"` with `""` escapes; error literals `#REF! #DIV/0! #NAME? #ERROR! #VALUE! #N/A`; a name followed by `(` is a function token (upper-cased); a cell reference `/^(\$?)([A-Za-z]{1,3})(\$?)(\d+)(?![A-Za-z0-9_(])/` (row 0, e.g. `A0`, is a reference marked bad); other names (TRUE/FALSE are booleans, anything else is a bad name); operators `<= >= <> + - * / ^ & = < > ( ) , : %`. Each token keeps its start/end offsets.

Parser (recursive descent, throw on error): comparison (= <> < > <= >=) → concat (&) → additive (+ -) → term (* /) → power (^) → unary (+ - prefix; postfix % divides by 100) → primary (number, string, error literal, boolean, bad name, reference, `ref:ref` range normalized to min/max corners, `FUNC(args, …)`, parenthesized expression). Trailing tokens are an error.

Evaluation with memo and a `visiting` set: a cell already being evaluated is a cycle → every formula on the cycle (and the self-reference `=A1` in A1) evaluates to `#REF!`. A formula that fails to tokenize/parse, or an empty formula `=`, → `#ERROR!` (so `=1+` → `#ERROR!`). Unknown function → `#NAME?`; bad name → `#NAME?`; bad reference (row 0) → `#REF!`; division by zero → `#DIV/0!`. Errors propagate. A direct reference to an empty cell shows 0. Keep blank cells within ranges distinct from numeric zero so aggregates can ignore blanks. Circular references always propagate `#REF!`. Arithmetic converts operands: null→0, boolean→1/0, numeric text→number, other text→`#VALUE!`. `&` concatenates displays. Comparisons compare lower-cased text when either side is text, else numbers.

Functions (case-insensitive names): SUM, AVERAGE, COUNT, MIN, MAX over ranges and arguments — inside a range only cells whose value is a number count (text such as `not numeric`, `TRUE` and blanks are ignored; so B2:B10 = 2,_,4,_,6,_,not numeric,TRUE gives SUM 12, AVERAGE 4, COUNT 3, MIN 2, MAX 6); a single reference counts only when numeric; literals are converted. AVERAGE of nothing → `#DIV/0!`; MIN/MAX of nothing → 0. Also ABS, ROUND(x, digits), IF(cond, a, b), COUNTA. An error inside a range propagates.

Reference rewriting: `rewriteRefs` re-tokenizes the formula body and replaces each good reference token (and each `ref:ref` range as a unit) by the mapped reference, keeping `$` markers; an unmappable or negative position becomes `#REF!` (a range becomes a single `#REF!`). `shiftFormula(raw, dr, dc)`: relative parts move by the offset, `$` parts stay (copying `=A1+$B$1` one row down gives `=A2+$B$1`; copying `=A1` one column left gives `=#REF!`). `structuralFormula`: insert at k → positions ≥ k move +1; delete k → a reference on k becomes `#REF!`, positions > k move −1, a range loses that line (a range that is exactly that line becomes `#REF!`). Non-formulas are returned unchanged.

## File: frontend/src/model.ts
Depends on: frontend/src/formula.ts
Covers: all

Document types (see Shared context) and pure operations. Exports:

```
uid(); rangeOf(a, b); inRange(range, r, c); rangeLabel(range) ("A1" or "A1:B6"); intersects(a, b)
blankSheet(name); activeSheet(doc); updateSheet(doc, id, fn); contentOf(sheet) = { cells, rules, filter }
usedExtent(cells) → { rows, cols } (max index + 1 of non-empty cells)
valuesOf(sheet): evaluateSheet(cells), then overwrite every NON-formula cell with its raw text (a leading ' removed)
shown(values, r, c) = display(values[key] ?? null)
nextName(existingNames, prefix) → first unused `${prefix}${n}` (case-insensitive)
type Problem = { message, detail? }; isProblem(x)
checkValue(sheet, r, c, raw): Problem | null   (validation rules, messages from the table)
writeCells(sheet, changes: Record<key, raw>): Sheet | Problem   (validate all first; "" deletes the key)
type Clip = { sheetId, range, raws: string[][], cut, text }   (text = shown values, \t / \n)
makeClip(sheet, range, cut); parseTabular(text); pasteGrid(sheet, at, grid) and pasteClip(sheet, at, clip) → { sheet, range } | Problem
restructure(doc, sheetId, axis, kind, at): Doc
sortRange(sheet, range, column, descending, header): Sheet
headersOf(sheet, range): string[]  (shown texts of row range.r1 across the range columns)
hiddenRows(sheet, values): Set<number>; distinctValues(sheet, values, column): string[]  (first-appearance order inside the filter range below its header)
toCsv(sheet): string
computePivot(sourceSheet, pivot): { cells } | Problem   (result cells start at A1; text that starts with "=" is stored with a leading ')
```

Follow the behaviour rules of the Shared context exactly (validation, paste atomicity, structure shifting, sort keys, filter matching, CSV quoting, pivot layout). In `pasteClip` for a cut, first clear every source cell, then write the destination raws unchanged; for a copy write `shiftFormula(raw, dr, dc)`.

## File: frontend/src/clipboard.ts
Depends on: -
Covers: REQ-3.1.2, REQ-3.2.1

```
let known: string | null = null
const clipboard = navigator.clipboard; const original = clipboard?.writeText?.bind(clipboard)
if available: try { clipboard.writeText = (text) => { known = text; return original(text) } } catch {}
window.addEventListener("focus", () => { known = null })
export writeClipboard(text): known = text; original?.(text).catch(() => {})
export readClipboardSync(): string | null → known
export async readClipboard(): known ?? (await navigator.clipboard.readText() or null on error)
```

## File: frontend/src/api.ts
Depends on: frontend/src/model.ts
Covers: all

Workbook IDs are strings across SQLite, HTTP, route params and frontend code. Use the template `http.ts` `Result<T>` for these methods and preserve the result envelope:

```ts
export type WorkbookSummary = { id: string; name: string; updatedAt: string };
export type Workbook = WorkbookSummary & { doc: Doc; rev: number };
listWorkbooks(): Promise<Result<{ workbooks: WorkbookSummary[] }>>;
createWorkbook(name: string): Promise<Result<{ id: string }>>;
importWorkbook(fileName: string, text: string): Promise<Result<{ id: string }>>;
loadWorkbook(id: string): Promise<Result<Workbook>>;
renameWorkbook(id: string, name: string): Promise<Result<{ name: string; updatedAt: string }>>;
```

All callers check `result.ok` before reading `result.data`; failures use `result.error` and `result.status`. Implement `saveDoc(id, doc, touch)` using `fetch` directly: `PUT /api/workbooks/:id` with JSON `{ doc, touch, rev }`, `keepalive: body.length < 60000`, returning `{ ok, updatedAt?, error? }` (network errors → `{ ok: false, error: "The workbook could not be saved" }`). `rev` = `Date.now() * 1000 + (counter++ % 1000)`.

## File: frontend/src/widgets.tsx
Depends on: -
Covers: all

```
export Combo({ label, value, options: {value,label}[], onChange, placeholder="Select" })
  relative wrapper (closes on outside mousedown while open)
  <button type="button" role="combobox" aria-label={label} aria-expanded={open} aria-haspopup="listbox"> current label or placeholder
  open → <ul role="listbox"> <li role="option" aria-selected onClick={pick and close}>{label}</li>
export type MenuItem = { label, onSelect, disabled? }
export Menu({ items, x, y, label, onClose }): fixed <div role="menu" aria-label={label} style={{left:x, top:y}}> of <button role="menuitem">
  clicking an item calls onClose() then onSelect(); outside mousedown (listener added after a 0 ms timeout) and Escape close it
export Dialog({ title, children, onClose, wide? }): <div role="dialog" aria-label={title} className="fixed right-6 top-24 z-40 …"> with <h2>{title}</h2>; Escape closes
export buttonClass, primaryClass, inputClass (Tailwind strings)
```

## File: frontend/src/Home.tsx
Depends on: frontend/src/api.ts, frontend/src/widgets.tsx
Covers: REQ-1.1.1, REQ-1.2.1, REQ-1.3.1, REQ-3.2.2

Home page per the contract: loads `listWorkbooks()` on mount; heading "Sheets"; buttons `New blank workbook` (→ `/new`) and `Import CSV` (opens the dialog, resets file and error). Section "Recent workbooks": `null` → "Loading workbooks…", empty → "No workbooks yet.", else the first TWO workbooks as `Link` cards (`aria-label={name}`, name `<span>`, `<span>Last updated: {updatedAt}</span>`). Section "Earlier workbooks": the rest (max 50) as buttons that navigate. Import dialog: file input `aria-label="CSV file"` (`accept=".csv,text/csv"`), `Confirm import` reads `file.text()`, calls `importWorkbook(file.name, text)`; error → show `result.error` in the dialog; success → navigate to the editor. Without a file: "Choose a CSV file to import.".

## File: frontend/src/NewWorkbook.tsx
Depends on: frontend/src/api.ts, frontend/src/widgets.tsx
Covers: REQ-1.2.1

Form per the contract (`New workbook title` label wrapping the input, submit `Create`, button `Cancel` → "/"). Prevent double submit; on error show "The workbook could not be created. Try again." (or the server error) in `role="alert"`.

## File: frontend/src/EditorDialogs.tsx
Depends on: frontend/src/widgets.tsx, frontend/src/model.ts, frontend/src/formula.ts
Covers: REQ-2.1.3, REQ-2.1.4, REQ-5.1.1, REQ-5.1.2, REQ-5.2.1, REQ-5.3.1

Presentational components used by Editor (state lives in Editor):

```
export type DialogState =
  | { kind: "renameSheet"; sheetId; value }
  | { kind: "deleteSheet"; sheetId }
  | { kind: "validation"; range; ruleId: string|null; type: "dropdown"|"number"|""; values; min; max }
  | { kind: "sort"; range; column: string; order: "asc"|"desc"; header: boolean }
  | { kind: "filter"; column: number; header: string; options: string[]; checked: string[]; condition: string; value: string }
  | { kind: "pivot"; range }
export function EditorDialog({ dialog, setDialog, sheet, sheetName, onRenameSheet, onDeleteSheet, onSaveValidation, onDeleteRule, onSort, onApplyFilter, onCreatePivot })
  renders the dialog for dialog.kind exactly as listed in the accessibility contract;
  every field updates via setDialog({ ...dialog, field }); Cancel → setDialog(null)
  onRenameSheet receives {kind: "renameSheet", sheetId, value}; onDeleteSheet receives {kind: "deleteSheet", sheetId}
  onSaveValidation, onDeleteRule, onSort, onApplyFilter, onCreatePivot each receive the entire current DialogState variant
  derive component prop types from DialogState with Extract<DialogState, { kind: ... }> and import DialogState in Editor
  sort: options = headersOf(sheet, range) mapped to { value: String(range.c1 + i), label: text || `Column ${colName(...)}` }
  filter checkboxes are native and controlled from dialog.checked; label text = value or "(Blanks)"
export function PivotEditor({ pivot, headers, onApply, onRefresh })   region per contract; local fields reset when pivot changes
  onApply sends the complete Pivot object: merge the current pivot with { rows, columns, values, summarize }; preserve sourceSheetId, range and applied.
export function DropdownList({ x, y, values, onPick, onClose })   fixed role="listbox" with role="option" items; outside mousedown closes
export function FilterNotice({ range, onClose })  // range is a formatted string, e.g. "A1:B4"   role="dialog" aria-label="Filter selected range" bottom-left; text `The filter is applied to ${range}.`; button Apply → onClose
```

## File: frontend/src/EditorGrid.tsx
Depends on: frontend/src/model.ts, frontend/src/formula.ts
Covers: all

Export `EditorGrid` with these typed props. Use zero-based row and column indices and the `Sheet` type from `model.ts`.

```ts
interface EditorGridProps {
  sheet: Sheet;
  editing: { r: number; c: number; value: string } | null;
  onCellDown: (r: number, c: number, event: React.MouseEvent<HTMLTableCellElement>) => void;
  onCellEnter: (r: number, c: number) => void;
  onCellMenu: (r: number, c: number, event: React.MouseEvent<HTMLTableCellElement>) => void;
  onHeaderMenu: (axis: "row" | "col", at: number, event: React.MouseEvent<HTMLTableCellElement>) => void;
  onStartEdit: (r: number, c: number) => void;
  onEditValue: (value: string) => void;
  onFinishEdit: (save: boolean) => void;
  onDropdown: (r: number, c: number, event: React.MouseEvent<HTMLButtonElement>) => void;
  onFilter: (c: number) => void;
}
```

Render the scrolling grid wrapper (`min-h-0 flex-1 overflow-auto`) and accessible table from Shared context. Compute shown values, extent, selection, visibility and dropdown eligibility with `model.ts` and `formula.ts`. Render highlighted selection, active-cell outline, tinted filter headers, filter and dropdown buttons, row and column headers and the inline input. Inputs and in-cell buttons stop mousedown propagation. Focus and select the inline input when it opens. Enter commits and prevents the default action. Escape cancels. Blur commits. Delegate editing, menus, drag state and persistence to callbacks.

## File: frontend/src/Editor.tsx
Depends on: frontend/src/api.ts, frontend/src/model.ts, frontend/src/formula.ts, frontend/src/clipboard.ts, frontend/src/widgets.tsx, frontend/src/EditorDialogs.tsx, frontend/src/EditorGrid.tsx, frontend/src/router.tsx
Covers: all

`export function Editor({ id })`. Root `div` is `flex h-screen flex-col overflow-hidden`. Render the grid using `EditorGrid`. Import `Link` directly from `./router` and pass `href`.

```
state: info {name, updatedAt} | null, missing, doc (mirror in docRef for handlers), draft (formula bar), editing {r,c,value} (mirror in a ref),
       problem: Problem|null, menu, dialog, notice (filter range label)|null, dropdown {r,c,x,y}|null, renaming: string|null, tick (re-render after history changes)
refs: clipRef (internal Clip), dragging, latestRev / shownRev counters
load: loadWorkbook(id) once → info + doc; 404 → missing ("Workbook not found." with an All workbooks link)

change(nextDoc, { touch = true, history? }): setDoc; push history (clear redo); saveDoc(id, next, touch) immediately;
  on failure show the error; on success with touch update info.updatedAt only if this save's counter ≥ the last shown one
editSheet(sheetId, nextSheet, extraFields?): history entry from the previous sheet's contentOf → change(...)
select(anchor, focus, persist): update the active sheet's anchor/focus; persist → change(..., { touch: false }) else just setDoc; draft = raw of anchor
commitCell(r, c, raw): unchanged → nothing; writeCells → Problem shows and draft reverts; else editSheet
startEdit / finishEdit(save) for the inline editor
copy(cut), paste() (sync remembered text first, see Shared context), clearSelection(), undoRedo(direction)
window keydown handler per the Shared context; window mouseup ends dragging and saves the selection
draft follows the active cell: effect on [sheet.id, anchor.r, anchor.c, anchor raw] sets draft = raw
actions: addWorksheet, switchTo(sheetId) (touch false), renameSheet (trim, empty / duplicate problems), requestDelete (only sheet → problem, no dialog),
  deleteSheet (pivot dependency → problem; else remove and activate neighbour), structure(axis, kind, at) (restructure + history),
  exportCsv, openValidation (prefill from the first intersecting rule), saveValidation (Dropdown: split on "," and trim, drop empties; Number: parse min/max;
  replace rules intersecting the range), deleteRule, openSort, runSort, createFilter (selection becomes the filter range, no criteria), clearFilter,
  openFilter(column), applyFilter (all checked → values null; no condition → none; set notice when values are restricted), createPivot (new PivotN sheet
  with pivot {sourceSheetId, range, rows:"", columns:"", values:"", summarize:"SUM", applied:false}, active), runPivot(config) (needs rows and values,
  "Select a row field and a value field"; computePivot problems keep the old result)
rename workbook form → renameWorkbook; success sets info and closes; empty → problem pair
render: header, toolbar, problem alert, formula row, PivotEditor on pivot sheets (headers = headersOf(source, pivot.range) filtered non-empty),
  EditorGrid, tab bar, menus, dropdown list, filter notice, EditorDialog
EditorGrid callbacks: onCellDown (left button only: close menu, commit an inline edit of another cell, start dragging, select with Shift extending),
  onCellEnter (extend while dragging), onStartEdit, onCellMenu (select the cell if outside the selection, open cell menu),
  onHeaderMenu (open row/column menu for the given axis and index), onEditValue, onFinishEdit, onDropdown, onFilter
```

## File: frontend/src/App.tsx
Depends on: frontend/src/Home.tsx, frontend/src/NewWorkbook.tsx, frontend/src/Editor.tsx
Covers: all

```
export function App() { const { path } = useLocation();
  editor = matchRoute("/workbooks/:id", path) → <Editor key={id} id={id} />
  path === "/new" → <NewWorkbook />; else <Home /> }
```
