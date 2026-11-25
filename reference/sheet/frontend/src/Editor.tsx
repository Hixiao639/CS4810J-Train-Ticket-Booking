// Workbook editor: header, toolbar, formula bar, pivot editor, grid, worksheet tabs and dialogs.
// Every change updates the page at once and is saved immediately (see api.saveDoc).
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent, type MouseEvent as ReactMouseEvent } from "react";
import { loadWorkbook, renameWorkbook, saveDoc } from "./api";
import { cellName, colName, key } from "./formula";
import {
  activeSheet, blankSheet, computePivot, contentOf, distinctValues, headersOf, hiddenRows, inRange, intersects, isProblem,
  makeClip, nextName, parseTabular, pasteClip, pasteGrid, rangeLabel, rangeOf, restructure, shown, sortRange, toCsv, uid,
  updateSheet, usedExtent, valuesOf, writeCells,
  type Clip, type Content, type Doc, type Pivot, type Pos, type Problem, type Range, type Rule, type Sheet, type Summary,
} from "./model";
import { Link } from "./router";
import { readClipboard, readClipboardSync, writeClipboard } from "./clipboard";
import { buttonClass, Combo, Dialog, inputClass, Menu, primaryClass, type MenuItem } from "./widgets";

type Entry = { sheetId: string; before: Content; after: Content };
const histories = new Map<string, { undo: Entry[]; redo: Entry[] }>();
const historyFor = (id: string) => {
  let h = histories.get(id);
  if (!h) { h = { undo: [], redo: [] }; histories.set(id, h); }
  return h;
};

type MenuState =
  | { kind: "data"; x: number; y: number }
  | { kind: "cell"; x: number; y: number }
  | { kind: "row"; x: number; y: number; index: number }
  | { kind: "col"; x: number; y: number; index: number }
  | { kind: "sheet"; x: number; y: number; sheetId: string };

type DialogState =
  | { kind: "renameSheet"; sheetId: string; value: string }
  | { kind: "deleteSheet"; sheetId: string }
  | { kind: "validation"; range: Range; ruleId: string | null; type: "dropdown" | "number" | ""; values: string; min: string; max: string }
  | { kind: "sort"; range: Range; column: string; order: "asc" | "desc"; header: boolean }
  | { kind: "filter"; column: number; header: string; options: string[]; checked: string[]; condition: string; value: string }
  | { kind: "pivot"; range: Range };

const CONDITIONS = ["Text contains", "Greater than", "Date is before", "Is empty", "Is not empty"];
const MIN_ROWS = 30, MIN_COLS = 12;

export function Editor({ id }: { id: string }) {
  const [info, setInfo] = useState<{ name: string; updatedAt: string } | null>(null);
  const [missing, setMissing] = useState(false);
  const [doc, setDocState] = useState<Doc | null>(null);
  const docRef = useRef<Doc | null>(null);
  const [draft, setDraft] = useState("");
  const [editing, setEditing] = useState<{ r: number; c: number; value: string } | null>(null);
  const editingRef = useRef<{ r: number; c: number; value: string } | null>(null);
  const [problem, setProblem] = useState<Problem | null>(null);
  const [menu, setMenu] = useState<MenuState | null>(null);
  const [dialog, setDialog] = useState<DialogState | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [dropdown, setDropdown] = useState<{ r: number; c: number; x: number; y: number } | null>(null);
  const [renaming, setRenaming] = useState<string | null>(null);
  const [, setTick] = useState(0);
  const clipRef = useRef<Clip | null>(null);
  const dragging = useRef(false);
  const latestRev = useRef(0);
  const shownRev = useRef(0);

  const setDoc = (next: Doc) => { docRef.current = next; setDocState(next); };

  useEffect(() => {
    let cancelled = false;
    loadWorkbook(id).then(result => {
      if (cancelled) return;
      if (!result.ok) { setMissing(true); return; }
      setInfo({ name: result.data.name, updatedAt: result.data.updatedAt });
      setDoc(result.data.doc);
    });
    return () => { cancelled = true; };
  }, [id]);

  /** Applies a new document: render now, save now. Content changes refresh "Last updated". */
  const change = useCallback((next: Doc, options: { touch?: boolean; history?: Entry } = {}) => {
    const touch = options.touch ?? true;
    setDoc(next);
    if (options.history) {
      const h = historyFor(id);
      h.undo.push(options.history);
      h.redo = [];
      setTick(t => t + 1);
    }
    const rev = ++latestRev.current;
    saveDoc(id, next, touch).then(result => {
      if (!result.ok) setProblem({ message: result.error || "The workbook could not be saved" });
      else if (touch && result.updatedAt && rev >= shownRev.current) { shownRev.current = rev; setInfo(i => (i ? { ...i, updatedAt: result.updatedAt! } : i)); }
    });
  }, [id]);

  const current = () => activeSheet(docRef.current!);

  /** Content change on one sheet, recorded for undo. */
  const editSheet = (sheetId: string, next: Sheet, extra?: Partial<Sheet>) => {
    const doc0 = docRef.current!;
    const before = doc0.sheets.find(s => s.id === sheetId)!;
    const updated = updateSheet(doc0, sheetId, () => ({ ...next, ...extra }));
    setProblem(null);
    change(updated, { history: { sheetId, before: contentOf(before), after: contentOf(next) } });
  };

  // ---------------------------------------------------------------- selection

  const select = (anchor: Pos, focus: Pos, persist: boolean) => {
    const doc0 = docRef.current!;
    const sheet = activeSheet(doc0);
    const next = updateSheet(doc0, sheet.id, s => ({ ...s, anchor, focus }));
    if (persist) change(next, { touch: false });
    else setDoc(next);
    setDraft(sheet.cells[key(anchor.r, anchor.c)] ?? "");
  };

  useEffect(() => {
    const up = () => {
      if (!dragging.current) return;
      dragging.current = false;
      const doc0 = docRef.current;
      if (doc0) change(doc0, { touch: false });
    };
    window.addEventListener("mouseup", up);
    return () => window.removeEventListener("mouseup", up);
  }, [change]);

  // ---------------------------------------------------------------- cell edits

  const commitCell = (r: number, c: number, raw: string): boolean => {
    const sheet = current();
    const old = sheet.cells[key(r, c)] ?? "";
    if (raw === old) { setDraft(old); return true; }
    const result = writeCells(sheet, { [key(r, c)]: raw });
    if (isProblem(result)) { setProblem(result); setDraft(old); return false; }
    editSheet(sheet.id, result as Sheet);
    setDraft(raw);
    return true;
  };

  const finishEdit = (save: boolean) => {
    const e = editingRef.current;
    if (!e) return;
    editingRef.current = null;
    setEditing(null);
    if (save) commitCell(e.r, e.c, e.value);
  };

  const startEdit = (r: number, c: number) => {
    const raw = current().cells[key(r, c)] ?? "";
    const next = { r, c, value: raw };
    editingRef.current = next;
    setEditing(next);
  };

  // ---------------------------------------------------------------- clipboard

  const selection = (): Range => { const s = current(); return rangeOf(s.anchor, s.focus); };

  const copy = (cut: boolean) => {
    const clip = makeClip(current(), selection(), cut);
    clipRef.current = clip;
    writeClipboard(clip.text);
  };

  const paste = async () => {
    // Synchronous when the clipboard text is known, so nothing can change it before it is used.
    let text = readClipboardSync();
    if (text === null) text = await readClipboard();
    const sheet = current();
    const sel = rangeOf(sheet.anchor, sheet.focus);
    const at = { r: sel.r1, c: sel.c1 };
    const clip = clipRef.current;
    let result;
    if (clip && clip.sheetId === sheet.id && (text === null || text === clip.text)) result = pasteClip(sheet, at, clip);
    else if (text !== null && text !== "") result = pasteGrid(sheet, at, parseTabular(text));
    else return;
    if (isProblem(result)) { setProblem(result); return; }
    if (clip?.cut && result) clipRef.current = null;
    const { sheet: next, range } = result as { sheet: Sheet; range: Range };
    editSheet(sheet.id, next, { anchor: { r: range.r1, c: range.c1 }, focus: { r: range.r2, c: range.c2 } });
  };

  const clearSelection = () => {
    const sheet = current();
    const sel = selection();
    const changes: Record<string, string> = {};
    for (let r = sel.r1; r <= sel.r2; r++) for (let c = sel.c1; c <= sel.c2; c++) if (sheet.cells[key(r, c)]) changes[key(r, c)] = "";
    if (Object.keys(changes).length === 0) return;
    const result = writeCells(sheet, changes);
    if (!isProblem(result)) editSheet(sheet.id, result as Sheet);
  };

  // ---------------------------------------------------------------- history

  const undoRedo = (direction: "undo" | "redo") => {
    const h = historyFor(id);
    const entry = direction === "undo" ? h.undo.pop() : h.redo.pop();
    if (!entry) return;
    (direction === "undo" ? h.redo : h.undo).push(entry);
    setTick(t => t + 1);
    const doc0 = docRef.current!;
    if (!doc0.sheets.some(s => s.id === entry.sheetId)) return;
    const content = direction === "undo" ? entry.before : entry.after;
    setProblem(null);
    change({ ...updateSheet(doc0, entry.sheetId, s => ({ ...s, ...content })), activeSheetId: entry.sheetId });
  };

  // ---------------------------------------------------------------- keyboard

  const keyHandler = useRef<(event: KeyboardEvent) => void>(() => undefined);
  keyHandler.current = (event: KeyboardEvent) => {
    if (!docRef.current) return;
    const target = event.target as HTMLElement | null;
    if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.isContentEditable)) return;
    if (dialog) return;
    const mod = event.ctrlKey || event.metaKey;
    const onGrid = !target || target === document.body || target.tagName === "TD" || target.tagName === "TABLE";
    if (!mod && !onGrid) return;
    const k = event.key.toLowerCase();
    if (mod && k === "c") { event.preventDefault(); copy(false); }
    else if (mod && k === "x") { event.preventDefault(); copy(true); }
    else if (mod && k === "v") { event.preventDefault(); void paste(); }
    else if (mod && k === "z") { event.preventDefault(); undoRedo(event.shiftKey ? "redo" : "undo"); }
    else if (mod && k === "y") { event.preventDefault(); undoRedo("redo"); }
    else if (!mod && (event.key === "Delete" || event.key === "Backspace")) { event.preventDefault(); clearSelection(); }
    else if (!mod && event.key === "Enter") { event.preventDefault(); const s = current(); startEdit(s.anchor.r, s.anchor.c); }
  };
  useEffect(() => {
    const listener = (event: KeyboardEvent) => keyHandler.current(event);
    window.addEventListener("keydown", listener);
    return () => window.removeEventListener("keydown", listener);
  }, []);

  // ---------------------------------------------------------------- derived view

  const sheet = doc ? activeSheet(doc) : null;
  const values = useMemo(() => (sheet ? valuesOf(sheet) : {}), [sheet?.cells]); // eslint-disable-line react-hooks/exhaustive-deps
  const anchorRaw = sheet ? sheet.cells[key(sheet.anchor.r, sheet.anchor.c)] ?? "" : "";
  useEffect(() => { setDraft(anchorRaw); }, [sheet?.id, sheet?.anchor.r, sheet?.anchor.c, anchorRaw]); // eslint-disable-line react-hooks/exhaustive-deps

  if (missing) return <main className="p-8"><p>Workbook not found.</p><Link href="/" className="text-green-700 underline">All workbooks</Link></main>;
  if (!doc || !sheet || !info) return <main className="p-8 text-sm text-gray-500">Loading workbook…</main>;

  const sel = rangeOf(sheet.anchor, sheet.focus);
  const hidden = hiddenRows(sheet, values);
  const used = usedExtent(sheet.cells);
  const rowCount = Math.max(MIN_ROWS, used.rows + 5, sel.r2 + 2);
  const colCount = Math.max(MIN_COLS, used.cols + 2, sel.c2 + 2);
  const h = historyFor(id);
  const dropdownRule = (r: number, c: number): Rule | undefined => sheet.rules.find(rule => rule.type === "dropdown" && inRange(rule.range, r, c));
  const filter = sheet.filter;

  // ---------------------------------------------------------------- actions

  const addWorksheet = () => {
    const doc0 = docRef.current!;
    const added = blankSheet(nextName(doc0.sheets.map(s => s.name), "Sheet"));
    setProblem(null);
    change({ sheets: [...doc0.sheets, added], activeSheetId: added.id });
  };

  const switchTo = (sheetId: string) => {
    const doc0 = docRef.current!;
    if (doc0.activeSheetId === sheetId) return;
    setEditing(null); editingRef.current = null;
    change({ ...doc0, activeSheetId: sheetId }, { touch: false });
  };

  const renameSheet = (event: FormEvent) => {
    event.preventDefault();
    if (dialog?.kind !== "renameSheet") return;
    const name = dialog.value.trim();
    const doc0 = docRef.current!;
    if (!name) { setProblem({ message: "Worksheet name cannot be empty", detail: "The worksheet name cannot be empty." }); return; }
    if (doc0.sheets.some(s => s.id !== dialog.sheetId && s.name.toLowerCase() === name.toLowerCase())) {
      setProblem({ message: "Worksheet name already exists", detail: "The worksheet name already exists." });
      return;
    }
    setProblem(null);
    setDialog(null);
    change(updateSheet(doc0, dialog.sheetId, s => ({ ...s, name })));
  };

  const requestDelete = (sheetId: string) => {
    if (docRef.current!.sheets.length <= 1) {
      setProblem({ message: "A workbook must contain at least one worksheet", detail: "Deletion blocked: a workbook must contain at least one worksheet." });
      return;
    }
    setProblem(null);
    setDialog({ kind: "deleteSheet", sheetId });
  };

  const deleteSheet = (sheetId: string) => {
    setDialog(null);
    const doc0 = docRef.current!;
    if (doc0.sheets.some(s => s.id !== sheetId && s.pivot?.sourceSheetId === sheetId)) {
      setProblem({ message: "Please delete or rebuild dependent pivot tables first" });
      return;
    }
    const index = doc0.sheets.findIndex(s => s.id === sheetId);
    const sheets = doc0.sheets.filter(s => s.id !== sheetId);
    const activeSheetId = doc0.activeSheetId === sheetId ? (sheets[index] ?? sheets[index - 1]).id : doc0.activeSheetId;
    setProblem(null);
    change({ sheets, activeSheetId });
  };

  const structure = (axis: "row" | "col", kind: "insert" | "delete", at: number) => {
    const doc0 = docRef.current!;
    const s = activeSheet(doc0);
    const next = restructure(doc0, s.id, axis, kind, at);
    const after = next.sheets.find(x => x.id === s.id)!;
    setProblem(null);
    const h0 = historyFor(id);
    h0.undo.push({ sheetId: s.id, before: contentOf(s), after: contentOf(after) });
    h0.redo = [];
    change(next);
  };

  const exportCsv = () => {
    const csv = toCsv(current());
    const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `${info.name} - ${current().name}.csv`.replace(/[\\/:*?"<>|]/g, "_");
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 10000);
  };

  const openValidation = () => {
    const s = current();
    const range = selection();
    const rule = s.rules.find(r => intersects(r.range, range));
    setProblem(null);
    setDialog({
      kind: "validation", range, ruleId: rule?.id ?? null, type: rule?.type ?? "",
      values: rule?.type === "dropdown" ? rule.values.join(", ") : "", min: rule?.type === "number" ? String(rule.min) : "", max: rule?.type === "number" ? String(rule.max) : "",
    });
  };

  const saveValidation = () => {
    if (dialog?.kind !== "validation") return;
    const s = current();
    let rule: Rule;
    if (dialog.type === "dropdown") {
      const items = dialog.values.split(",").map(v => v.trim()).filter(Boolean);
      if (items.length === 0) { setProblem({ message: "Enter at least one allowed value" }); return; }
      rule = { id: uid(), range: dialog.range, type: "dropdown", values: items, min: 0, max: 0 };
    } else if (dialog.type === "number") {
      const min = Number(dialog.min.trim()), max = Number(dialog.max.trim());
      if (dialog.min.trim() === "" || dialog.max.trim() === "" || Number.isNaN(min) || Number.isNaN(max) || min > max) {
        setProblem({ message: "Enter a valid minimum and maximum" });
        return;
      }
      rule = { id: uid(), range: dialog.range, type: "number", values: [], min, max };
    } else { setProblem({ message: "Choose a rule type" }); return; }
    const rules = s.rules.filter(r => r.id !== dialog.ruleId && !intersects(r.range, dialog.range));
    setDialog(null);
    editSheet(s.id, { ...s, rules: [...rules, rule] });
  };

  const deleteRule = () => {
    if (dialog?.kind !== "validation" || !dialog.ruleId) return;
    const s = current();
    setDialog(null);
    editSheet(s.id, { ...s, rules: s.rules.filter(r => r.id !== dialog.ruleId) });
  };

  const openSort = () => {
    setProblem(null);
    setDialog({ kind: "sort", range: selection(), column: "", order: "asc", header: false });
  };

  const runSort = () => {
    if (dialog?.kind !== "sort") return;
    if (dialog.column === "") { setProblem({ message: "Choose a column to sort by" }); return; }
    const s = current();
    setDialog(null);
    editSheet(s.id, sortRange(s, dialog.range, Number(dialog.column), dialog.order === "desc", dialog.header));
  };

  const createFilter = () => {
    const s = current();
    const range = selection();
    editSheet(s.id, { ...s, filter: { range, criteria: {} } });
  };

  const clearFilter = () => {
    const s = current();
    if (!s.filter) return;
    setNotice(null);
    editSheet(s.id, { ...s, filter: null });
  };

  const openFilter = (column: number) => {
    const s = current();
    if (!s.filter) return;
    const options = distinctValues(s, values, column);
    const criterion = s.filter.criteria[String(column)];
    setProblem(null);
    setDialog({
      kind: "filter", column, header: shown(values, s.filter.range.r1, column), options,
      checked: criterion?.values ? options.filter(o => criterion.values!.includes(o)) : options,
      condition: criterion?.condition?.type ?? "", value: criterion?.condition?.value ?? "",
    });
  };

  const applyFilter = () => {
    if (dialog?.kind !== "filter") return;
    const s = current();
    if (!s.filter) { setDialog(null); return; }
    const valuesCriterion = dialog.checked.length === dialog.options.length ? null : dialog.checked;
    const condition = dialog.condition ? { type: dialog.condition, value: dialog.value } : null;
    const criteria = { ...s.filter.criteria };
    if (!valuesCriterion && !condition) delete criteria[String(dialog.column)];
    else criteria[String(dialog.column)] = { values: valuesCriterion, condition };
    setDialog(null);
    editSheet(s.id, { ...s, filter: { ...s.filter, criteria } });
    if (valuesCriterion) setNotice(rangeLabel(s.filter.range));
  };

  const createPivot = () => {
    if (dialog?.kind !== "pivot") return;
    const doc0 = docRef.current!;
    const source = activeSheet(doc0);
    const pivotSheet: Sheet = {
      ...blankSheet(nextName(doc0.sheets.map(s => s.name), "Pivot")),
      pivot: { sourceSheetId: source.id, range: dialog.range, rows: "", columns: "", values: "", summarize: "SUM", applied: false },
    };
    setDialog(null);
    setProblem(null);
    change({ sheets: [...doc0.sheets, pivotSheet], activeSheetId: pivotSheet.id });
  };

  const runPivot = (config: Pivot) => {
    const doc0 = docRef.current!;
    const target = activeSheet(doc0);
    const source = doc0.sheets.find(s => s.id === config.sourceSheetId);
    if (!source) { setProblem({ message: "The pivot source worksheet is no longer available" }); return; }
    if (!config.rows || !config.values) { setProblem({ message: "Select a row field and a value field" }); return; }
    const result = computePivot(source, config);
    if (isProblem(result)) { setProblem(result); return; }
    setProblem(null);
    change(updateSheet(doc0, target.id, s => ({ ...s, cells: (result as { cells: Record<string, string> }).cells, pivot: { ...config, applied: true } })));
  };

  // ---------------------------------------------------------------- menus

  const menuItems = (m: MenuState): MenuItem[] => {
    switch (m.kind) {
      case "data": return [
        { label: "Sort range", onSelect: openSort },
        { label: "Create filter", onSelect: createFilter },
        { label: "Clear filter", onSelect: clearFilter },
        { label: "Data validation", onSelect: openValidation },
        { label: "Create pivot table", onSelect: () => { setProblem(null); setDialog({ kind: "pivot", range: selection() }); } },
      ];
      case "cell": return [
        { label: "Cut", onSelect: () => copy(true) },
        { label: "Copy", onSelect: () => copy(false) },
        { label: "Paste", onSelect: () => void paste() },
      ];
      case "row": return [
        { label: "Insert 1 row above", onSelect: () => structure("row", "insert", m.index) },
        { label: "Insert 1 row below", onSelect: () => structure("row", "insert", m.index + 1) },
        { label: "Delete row", onSelect: () => structure("row", "delete", m.index) },
      ];
      case "col": return [
        { label: "Insert 1 column left", onSelect: () => structure("col", "insert", m.index) },
        { label: "Insert 1 column right", onSelect: () => structure("col", "insert", m.index + 1) },
        { label: "Delete column", onSelect: () => structure("col", "delete", m.index) },
      ];
      case "sheet": {
        const target = doc.sheets.find(s => s.id === m.sheetId);
        return [
          { label: "Rename", onSelect: () => { setProblem(null); setDialog({ kind: "renameSheet", sheetId: m.sheetId, value: target?.name ?? "" }); } },
          { label: "Delete", onSelect: () => requestDelete(m.sheetId) },
        ];
      }
    }
  };

  // ---------------------------------------------------------------- grid events

  const onCellDown = (event: ReactMouseEvent, r: number, c: number) => {
    if (event.button !== 0) return;
    setMenu(null);
    if (editingRef.current && (editingRef.current.r !== r || editingRef.current.c !== c)) finishEdit(true);
    dragging.current = true;
    if (event.shiftKey) select(current().anchor, { r, c }, false);
    else select({ r, c }, { r, c }, false);
  };
  const onCellEnter = (r: number, c: number) => {
    if (!dragging.current) return;
    const s = current();
    if (s.focus.r === r && s.focus.c === c) return;
    select(s.anchor, { r, c }, false);
  };
  const onCellMenu = (event: ReactMouseEvent, r: number, c: number) => {
    event.preventDefault();
    if (!inRange(selection(), r, c)) select({ r, c }, { r, c }, true);
    setMenu({ kind: "cell", x: event.clientX, y: event.clientY });
  };

  const renameSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (renaming === null) return;
    const name = renaming.trim();
    if (!name) { setProblem({ message: "Workbook name cannot be empty", detail: "The workbook name cannot be empty." }); return; }
    const result = await renameWorkbook(id, name);
    if (!result.ok) { setProblem({ message: result.error || "The workbook could not be renamed" }); return; }
    setProblem(null);
    setRenaming(null);
    setInfo({ name: result.data.name, updatedAt: result.data.updatedAt });
  };

  const pivot = sheet.pivot;
  const pivotSource = pivot ? doc.sheets.find(s => s.id === pivot.sourceSheetId) : undefined;

  return (
    <div className="flex h-screen flex-col overflow-hidden bg-gray-50 text-gray-900">
      <header className="flex flex-wrap items-center gap-3 border-b border-gray-200 bg-white px-4 py-2">
        <Link href="/" className="text-sm font-semibold text-green-700">All workbooks</Link>
        <h1 className="text-lg font-semibold">{info.name}</h1>
        <button type="button" className={buttonClass} onClick={() => { setRenaming(info.name); setProblem(null); }}>Rename workbook</button>
        <span className="text-xs text-gray-500">{`Last updated: ${info.updatedAt}`}</span>
        {renaming !== null && (
          <form onSubmit={renameSubmit} className="flex items-center gap-2">
            <input aria-label="Workbook name" className={`${inputClass} w-56`} value={renaming} autoFocus onChange={e => setRenaming(e.target.value)} />
            <button type="submit" className={primaryClass}>Save</button>
            <button type="button" className={buttonClass} onClick={() => setRenaming(null)}>Cancel</button>
          </form>
        )}
      </header>

      <div role="toolbar" aria-label="Spreadsheet toolbar" className="flex items-center gap-2 border-b border-gray-200 bg-white px-4 py-1.5">
        <button type="button" className={buttonClass} disabled={h.undo.length === 0} onClick={() => undoRedo("undo")}>Undo</button>
        <button type="button" className={buttonClass} disabled={h.redo.length === 0} onClick={() => undoRedo("redo")}>Redo</button>
        <button type="button" className={buttonClass} aria-haspopup="menu" onClick={e => { const r = e.currentTarget.getBoundingClientRect(); setMenu({ kind: "data", x: r.left, y: r.bottom + 2 }); }}>Data</button>
        <button type="button" className={buttonClass} onClick={exportCsv}>Export CSV</button>
      </div>

      {problem && (
        <div role="alert" className="border-b border-red-200 bg-red-50 px-4 py-1.5 text-sm text-red-800">
          <p className="font-medium">{problem.message}</p>
          {problem.detail && <p className="text-xs">{problem.detail}</p>}
        </div>
      )}

      <div className="flex items-center gap-2 border-b border-gray-200 bg-white px-4 py-1">
        <span className="w-16 rounded border border-gray-200 px-2 py-0.5 text-center font-mono text-xs" aria-label="Selected cell">{rangeLabel(sel)}</span>
        <input aria-label="Formula bar" className="flex-1 rounded border border-gray-300 px-2 py-0.5 font-mono text-sm" value={draft}
          onChange={e => setDraft(e.target.value)}
          onKeyDown={e => {
            if (e.key === "Enter") { e.preventDefault(); const s = current(); commitCell(s.anchor.r, s.anchor.c, draft); }
            else if (e.key === "Escape") { e.preventDefault(); setDraft(anchorRaw); }
          }} />
      </div>

      {pivot && (
        <PivotEditor key={sheet.id} pivot={pivot} headers={pivotSource ? headersOf(pivotSource, pivot.range).filter(Boolean) : []}
          onApply={runPivot} onRefresh={() => (pivot.applied ? runPivot(pivot) : setProblem({ message: "Apply the pivot table before refreshing it" }))} />
      )}

      <div className="min-h-0 flex-1 overflow-auto">
        <table role="grid" aria-label="Worksheet grid" aria-multiselectable="true" className="select-none border-collapse bg-white text-sm" style={{ tableLayout: "fixed" }}>
          <thead>
            <tr role="row">
              <th className="sticky top-0 z-10 w-12 border border-gray-200 bg-gray-100" aria-hidden="true" />
              {Array.from({ length: colCount }, (_, c) => (
                <th key={c} role="columnheader" className="sticky top-0 z-10 w-24 border border-gray-200 bg-gray-100 text-xs font-medium text-gray-600"
                  onContextMenu={e => { e.preventDefault(); setMenu({ kind: "col", x: e.clientX, y: e.clientY, index: c }); }}>{colName(c)}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {Array.from({ length: rowCount }, (_, r) => (
              <tr key={r} role="row" className={hidden.has(r) ? "filtered-row" : undefined} aria-hidden={undefined}>
                <th role="rowheader" className="border border-gray-200 bg-gray-100 text-xs font-medium text-gray-600"
                  onContextMenu={e => { e.preventDefault(); setMenu({ kind: "row", x: e.clientX, y: e.clientY, index: r }); }}>{r + 1}</th>
                {Array.from({ length: colCount }, (_, c) => {
                  const selected = inRange(sel, r, c);
                  const isAnchor = sheet.anchor.r === r && sheet.anchor.c === c;
                  const isEditing = editing && editing.r === r && editing.c === c;
                  const rule = dropdownRule(r, c);
                  const filterHeader = filter && r === filter.range.r1 && c >= filter.range.c1 && c <= filter.range.c2;
                  const text = shown(values, r, c);
                  return (
                    <td key={c} role="gridcell" aria-label={cellName(r, c)} aria-selected={selected}
                      className={`relative h-6 w-24 overflow-hidden whitespace-nowrap border border-gray-200 px-1 ${selected ? "bg-blue-50" : ""} ${isAnchor ? "outline outline-2 -outline-offset-2 outline-blue-600" : ""} ${filterHeader ? "bg-green-50 font-medium" : ""}`}
                      onMouseDown={e => onCellDown(e, r, c)} onMouseEnter={() => onCellEnter(r, c)}
                      onDoubleClick={() => startEdit(r, c)} onContextMenu={e => onCellMenu(e, r, c)}>
                      {isEditing ? (
                        <input aria-label={`Edit ${cellName(r, c)}`} autoFocus className="absolute inset-0 w-full border-2 border-blue-600 px-1 text-sm outline-none"
                          value={editing!.value}
                          onChange={e => { const next = { ...editing!, value: e.target.value }; editingRef.current = next; setEditing(next); }}
                          onKeyDown={e => {
                            if (e.key === "Enter") { e.preventDefault(); finishEdit(true); }
                            else if (e.key === "Escape") { e.preventDefault(); finishEdit(false); }
                          }}
                          onBlur={() => finishEdit(true)} onMouseDown={e => e.stopPropagation()} />
                      ) : text}
                      {!isEditing && filterHeader && (
                        <button type="button" aria-label={`Filter ${text}`} className="absolute right-0.5 top-0.5 h-4 w-4 rounded bg-green-200"
                          style={{ clipPath: "polygon(15% 30%, 85% 30%, 50% 80%)" }}
                          onMouseDown={e => e.stopPropagation()} onClick={() => openFilter(c)} />
                      )}
                      {!isEditing && rule && (
                        <button type="button" aria-label={`Open dropdown for ${cellName(r, c)}`} className="absolute right-0.5 top-1 h-4 w-4 bg-gray-500"
                          style={{ clipPath: "polygon(20% 35%, 80% 35%, 50% 75%)" }}
                          onMouseDown={e => e.stopPropagation()}
                          onClick={e => { const b = e.currentTarget.getBoundingClientRect(); setDropdown({ r, c, x: b.left - 120, y: b.bottom + 2 }); }} />
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="flex items-center gap-1 border-t border-gray-200 bg-white px-2 py-1">
        <button type="button" className={buttonClass} onClick={addWorksheet}>Add worksheet</button>
        <div role="tablist" aria-label="Worksheets" className="flex items-center gap-1">
          {doc.sheets.map(s => (
            <div key={s.id} className={`flex items-center rounded-t border ${s.id === sheet.id ? "border-green-600 bg-green-50" : "border-gray-200"}`}>
              <button type="button" role="tab" aria-selected={s.id === sheet.id} className="px-3 py-1 text-sm" onClick={() => switchTo(s.id)}>{s.name}</button>
              <button type="button" aria-label={`Worksheet options for ${s.name}`} className="px-1 text-xs text-gray-500"
                onClick={e => { const b = e.currentTarget.getBoundingClientRect(); setMenu({ kind: "sheet", x: b.left, y: b.top - 80, sheetId: s.id }); }}>▾</button>
            </div>
          ))}
        </div>
      </div>

      {menu && <Menu label={menu.kind === "data" ? "Data" : "Actions"} items={menuItems(menu)} x={menu.x} y={menu.y} onClose={() => setMenu(null)} />}

      {dropdown && (() => {
        const rule = dropdownRule(dropdown.r, dropdown.c);
        if (!rule) return null;
        return (
          <DropdownList x={dropdown.x} y={dropdown.y} values={rule.values} onClose={() => setDropdown(null)}
            onPick={value => { setDropdown(null); select({ r: dropdown.r, c: dropdown.c }, { r: dropdown.r, c: dropdown.c }, false); commitCell(dropdown.r, dropdown.c, value); }} />
        );
      })()}

      {notice && (
        <div role="dialog" aria-label="Filter selected range" className="fixed bottom-14 left-4 z-30 w-72 rounded-lg border border-gray-300 bg-white p-3 text-sm shadow-lg">
          <h2 className="font-semibold">Filter selected range</h2>
          <p className="my-1 text-gray-600">{`The filter is applied to ${notice}.`}</p>
          <button type="button" className={primaryClass} onClick={() => setNotice(null)}>Apply</button>
        </div>
      )}

      {dialog?.kind === "renameSheet" && (
        <Dialog title="Rename worksheet" onClose={() => setDialog(null)}>
          <form onSubmit={renameSheet} className="space-y-3">
            <label className="block text-sm">Worksheet name
              <input aria-label="Worksheet name" autoFocus className={`${inputClass} mt-1`} value={dialog.value} onChange={e => setDialog({ ...dialog, value: e.target.value })} />
            </label>
            <div className="flex gap-2">
              <button type="submit" className={primaryClass}>Save</button>
              <button type="button" className={buttonClass} onClick={() => setDialog(null)}>Cancel</button>
            </div>
          </form>
        </Dialog>
      )}

      {dialog?.kind === "deleteSheet" && (
        <Dialog title="Delete worksheet" onClose={() => setDialog(null)}>
          <p className="mb-3 text-sm">{`Delete the worksheet "${doc.sheets.find(s => s.id === dialog.sheetId)?.name ?? ""}" and all of its data?`}</p>
          <div className="flex gap-2">
            <button type="button" className="rounded bg-red-700 px-3 py-1 text-sm text-white" onClick={() => deleteSheet(dialog.sheetId)}>Delete worksheet</button>
            <button type="button" className={buttonClass} onClick={() => setDialog(null)}>Cancel</button>
          </div>
        </Dialog>
      )}

      {dialog?.kind === "validation" && (
        <Dialog title="Data validation" onClose={() => setDialog(null)}>
          <p className="mb-2 text-xs text-gray-500">{`Range: ${rangeLabel(dialog.range)}`}</p>
          <div className="mb-2 flex items-center gap-2 text-sm"><span>Rule type</span>
            <Combo label="Rule type" value={dialog.type} options={[{ value: "dropdown", label: "Dropdown" }, { value: "number", label: "Number range" }]}
              onChange={v => setDialog({ ...dialog, type: v as "dropdown" | "number" })} />
          </div>
          {dialog.type === "dropdown" && (
            <label className="block text-sm">Allowed values
              <input aria-label="Allowed values" className={`${inputClass} mt-1`} value={dialog.values} onChange={e => setDialog({ ...dialog, values: e.target.value })} />
            </label>
          )}
          {dialog.type === "number" && (
            <div className="flex gap-2">
              <label className="block text-sm">Minimum<input aria-label="Minimum" className={`${inputClass} mt-1`} value={dialog.min} onChange={e => setDialog({ ...dialog, min: e.target.value })} /></label>
              <label className="block text-sm">Maximum<input aria-label="Maximum" className={`${inputClass} mt-1`} value={dialog.max} onChange={e => setDialog({ ...dialog, max: e.target.value })} /></label>
            </div>
          )}
          <div className="mt-3 flex gap-2">
            <button type="button" className={primaryClass} onClick={saveValidation}>Save</button>
            {dialog.ruleId && <button type="button" className={buttonClass} onClick={deleteRule}>Delete rule</button>}
            <button type="button" className={buttonClass} onClick={() => setDialog(null)}>Cancel</button>
          </div>
        </Dialog>
      )}

      {dialog?.kind === "sort" && (() => {
        const headers = headersOf(sheet, dialog.range);
        const options = headers.map((text, i) => ({ value: String(dialog.range.c1 + i), label: text || `Column ${colName(dialog.range.c1 + i)}` }));
        return (
          <Dialog title="Sort range" onClose={() => setDialog(null)}>
            <p className="mb-2 text-xs text-gray-500">{`Range: ${rangeLabel(dialog.range)}`}</p>
            <div className="mb-2 flex items-center gap-2 text-sm"><span className="w-16">Sort by</span>
              <Combo label="Sort by" value={dialog.column} options={options} onChange={v => setDialog({ ...dialog, column: v })} />
            </div>
            <div className="mb-2 flex items-center gap-2 text-sm"><span className="w-16">Order</span>
              <Combo label="Order" value={dialog.order} options={[{ value: "asc", label: "Ascending" }, { value: "desc", label: "Descending" }]}
                onChange={v => setDialog({ ...dialog, order: v as "asc" | "desc" })} />
            </div>
            <label className="mb-3 flex items-center gap-2 text-sm">
              <input type="checkbox" checked={dialog.header} onChange={e => setDialog({ ...dialog, header: e.target.checked })} />Data has header row
            </label>
            <div className="flex gap-2">
              <button type="button" className={primaryClass} onClick={runSort}>Sort</button>
              <button type="button" className={buttonClass} onClick={() => setDialog(null)}>Cancel</button>
            </div>
          </Dialog>
        );
      })()}

      {dialog?.kind === "filter" && (
        <Dialog title={`Filter ${dialog.header}`} onClose={() => setDialog(null)} wide>
          <div className="mb-2 flex gap-2">
            <button type="button" className={buttonClass} onClick={() => setDialog({ ...dialog, checked: dialog.options })}>Select all</button>
            <button type="button" className={buttonClass} onClick={() => setDialog({ ...dialog, checked: [] })}>Clear selection</button>
          </div>
          <div className="mb-3 max-h-40 overflow-auto rounded border border-gray-200 p-2">
            {dialog.options.map(option => (
              <label key={option} className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={dialog.checked.includes(option)} aria-label={option === "" ? "(Blanks)" : option}
                  onChange={e => setDialog({ ...dialog, checked: e.target.checked ? [...dialog.checked, option] : dialog.checked.filter(v => v !== option) })} />
                {option === "" ? "(Blanks)" : option}
              </label>
            ))}
          </div>
          <div className="mb-2 flex items-center gap-2 text-sm"><span className="w-20">Condition</span>
            <Combo label="Condition" value={dialog.condition} placeholder="None"
              options={[{ value: "", label: "None" }, ...CONDITIONS.map(c => ({ value: c, label: c }))]}
              onChange={v => setDialog({ ...dialog, condition: v })} />
          </div>
          <label className="mb-3 block text-sm">Value
            <input aria-label="Value" className={`${inputClass} mt-1`} value={dialog.value} onChange={e => setDialog({ ...dialog, value: e.target.value })} />
          </label>
          <div className="flex gap-2">
            <button type="button" className={primaryClass} onClick={applyFilter}>Apply</button>
            <button type="button" className={buttonClass} onClick={() => setDialog(null)}>Cancel</button>
          </div>
        </Dialog>
      )}

      {dialog?.kind === "pivot" && (
        <Dialog title="Create pivot table" onClose={() => setDialog(null)}>
          <p className="mb-2 text-sm">{`Source range: ${rangeLabel(dialog.range)}`}</p>
          <label className="mb-3 flex items-center gap-2 text-sm"><input type="radio" name="pivot-destination" defaultChecked />New worksheet</label>
          <div className="flex gap-2">
            <button type="button" className={primaryClass} onClick={createPivot}>Create</button>
            <button type="button" className={buttonClass} onClick={() => setDialog(null)}>Cancel</button>
          </div>
        </Dialog>
      )}
    </div>
  );
}

function PivotEditor({ pivot, headers, onApply, onRefresh }: { pivot: Pivot; headers: string[]; onApply: (config: Pivot) => void; onRefresh: () => void }) {
  const [config, setConfig] = useState<Pivot>(pivot);
  useEffect(() => { setConfig(pivot); }, [pivot]);
  const fields = headers.map(h => ({ value: h, label: h }));
  return (
    <section role="region" aria-label="Pivot table editor" className="flex flex-wrap items-center gap-3 border-b border-gray-200 bg-white px-4 py-2 text-sm">
      <span className="font-semibold">Pivot table</span>
      <span>Rows</span><Combo label="Rows" value={config.rows} options={fields} onChange={v => setConfig({ ...config, rows: v })} />
      <span>Columns</span><Combo label="Columns" value={config.columns} placeholder="None" options={[{ value: "", label: "None" }, ...fields]} onChange={v => setConfig({ ...config, columns: v })} />
      <span>Values</span><Combo label="Values" value={config.values} options={fields} onChange={v => setConfig({ ...config, values: v })} />
      <span>Summarize by</span><Combo label="Summarize by" value={config.summarize} options={(["SUM", "COUNT", "AVERAGE"] as Summary[]).map(s => ({ value: s, label: s }))}
        onChange={v => setConfig({ ...config, summarize: v as Summary })} />
      <button type="button" className={primaryClass} onClick={() => onApply(config)}>Apply</button>
      <button type="button" className={buttonClass} onClick={onRefresh}>Refresh pivot table</button>
    </section>
  );
}

function DropdownList({ x, y, values, onPick, onClose }: { x: number; y: number; values: string[]; onPick: (value: string) => void; onClose: () => void }) {
  const ref = useRef<HTMLUListElement>(null);
  useEffect(() => {
    const close = (event: MouseEvent) => { if (!ref.current?.contains(event.target as Node)) onClose(); };
    const timer = window.setTimeout(() => window.addEventListener("mousedown", close), 0);
    return () => { window.clearTimeout(timer); window.removeEventListener("mousedown", close); };
  }, [onClose]);
  return (
    <ul ref={ref} role="listbox" style={{ left: Math.max(4, x), top: y }} className="fixed z-50 w-44 rounded border border-gray-300 bg-white text-sm shadow-lg">
      {values.map(v => <li key={v} role="option" aria-selected={false} className="cursor-pointer px-2 py-1 hover:bg-blue-50" onClick={() => onPick(v)}>{v}</li>)}
    </ul>
  );
}
