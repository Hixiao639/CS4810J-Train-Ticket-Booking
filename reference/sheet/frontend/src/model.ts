// Workbook document model and pure operations. The whole document is stored as JSON on the server;
// every operation here returns a new document and never mutates its input.
import { cellName, display, evaluateSheet, formatNumber, isError, key, literalValue, shiftFormula, structuralFormula, type Cells, type Value } from "./formula";

export type Pos = { r: number; c: number };
export type Range = { r1: number; c1: number; r2: number; c2: number };
export type Rule = { id: string; range: Range; type: "dropdown" | "number"; values: string[]; min: number; max: number };
export type Condition = { type: string; value: string };
export type Criterion = { values: string[] | null; condition: Condition | null };
export type Filter = { range: Range; criteria: Record<string, Criterion> };
export type Summary = "SUM" | "COUNT" | "AVERAGE";
export type Pivot = { sourceSheetId: string; range: Range; rows: string; columns: string; values: string; summarize: Summary; applied: boolean };
export type Sheet = { id: string; name: string; cells: Cells; anchor: Pos; focus: Pos; rules: Rule[]; filter: Filter | null; pivot: Pivot | null };
export type Doc = { sheets: Sheet[]; activeSheetId: string };
export type Problem = { message: string; detail?: string };
export type Content = Pick<Sheet, "cells" | "rules" | "filter">;

export const uid = () => Math.random().toString(36).slice(2, 10);
export const rangeOf = (a: Pos, b: Pos): Range => ({ r1: Math.min(a.r, b.r), c1: Math.min(a.c, b.c), r2: Math.max(a.r, b.r), c2: Math.max(a.c, b.c) });
export const inRange = (g: Range, r: number, c: number) => r >= g.r1 && r <= g.r2 && c >= g.c1 && c <= g.c2;
export const rangeLabel = (g: Range) => (g.r1 === g.r2 && g.c1 === g.c2 ? cellName(g.r1, g.c1) : `${cellName(g.r1, g.c1)}:${cellName(g.r2, g.c2)}`);
export const intersects = (a: Range, b: Range) => a.r1 <= b.r2 && b.r1 <= a.r2 && a.c1 <= b.c2 && b.c1 <= a.c2;

export function blankSheet(name: string): Sheet {
  return { id: uid(), name, cells: {}, anchor: { r: 0, c: 0 }, focus: { r: 0, c: 0 }, rules: [], filter: null, pivot: null };
}

export function activeSheet(doc: Doc): Sheet {
  return doc.sheets.find(s => s.id === doc.activeSheetId) ?? doc.sheets[0];
}

export function updateSheet(doc: Doc, id: string, change: (s: Sheet) => Sheet): Doc {
  return { ...doc, sheets: doc.sheets.map(s => (s.id === id ? change(s) : s)) };
}

export const contentOf = (s: Sheet): Content => ({ cells: s.cells, rules: s.rules, filter: s.filter });

export function usedExtent(cells: Cells): { rows: number; cols: number } {
  let rows = 0, cols = 0;
  for (const [k, v] of Object.entries(cells)) {
    if (v === "") continue;
    const [r, c] = k.split(",").map(Number);
    rows = Math.max(rows, r + 1); cols = Math.max(cols, c + 1);
  }
  return { rows, cols };
}

/** Shown value per cell: formulas give their result, other cells show their text as entered. */
export function valuesOf(sheet: Sheet): Record<string, Value> {
  const values = evaluateSheet(sheet.cells);
  for (const [k, raw] of Object.entries(sheet.cells)) if (!raw.startsWith("=")) values[k] = raw.startsWith("'") ? raw.slice(1) : raw;
  return values;
}

const NUMERIC = /^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$/;
const numberOf = (v: Value): number => (typeof v === "number" ? v : typeof v === "string" && NUMERIC.test(v.trim()) ? Number(v.trim()) : NaN);

export function shown(values: Record<string, Value>, r: number, c: number): string {
  return display(values[key(r, c)] ?? null);
}

export function nextName(existing: string[], prefix: string): string {
  const taken = new Set(existing.map(n => n.toLowerCase()));
  for (let i = 1; ; i++) if (!taken.has(`${prefix}${i}`.toLowerCase())) return `${prefix}${i}`;
}

// ---------------------------------------------------------------- validation

export function numberProblem(rule: Rule): Problem {
  return { message: `Please enter a number between ${rule.min} and ${rule.max}`, detail: `Please enter a number from ${rule.min} to ${rule.max}` };
}

export function checkValue(sheet: Sheet, r: number, c: number, raw: string): Problem | null {
  if (raw === "") return null;
  for (const rule of sheet.rules) {
    if (!inRange(rule.range, r, c)) continue;
    if (rule.type === "number") {
      const t = raw.trim();
      const n = /^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$/.test(t) ? Number(t) : NaN;
      if (!(n >= rule.min && n <= rule.max)) return numberProblem(rule);
    } else if (!rule.values.includes(raw.trim())) {
      return { message: `Please select one of the following values: ${rule.values.join(", ")}` };
    }
  }
  return null;
}

/** Writes several cells at once; any invalid value rejects the whole write. */
export function writeCells(sheet: Sheet, changes: Record<string, string>): Sheet | Problem {
  for (const [k, raw] of Object.entries(changes)) {
    const [r, c] = k.split(",").map(Number);
    const problem = checkValue(sheet, r, c, raw);
    if (problem) return problem;
  }
  const cells = { ...sheet.cells };
  for (const [k, raw] of Object.entries(changes)) {
    if (raw === "") delete cells[k];
    else cells[k] = raw;
  }
  return { ...sheet, cells };
}

export const isProblem = (x: unknown): x is Problem => typeof x === "object" && x !== null && "message" in x && !("cells" in x);

// ---------------------------------------------------------------- clipboard

export type Clip = { sheetId: string; range: Range; raws: string[][]; cut: boolean; text: string };

export function makeClip(sheet: Sheet, range: Range, cut: boolean): Clip {
  const values = valuesOf(sheet);
  const raws: string[][] = [], lines: string[] = [];
  for (let r = range.r1; r <= range.r2; r++) {
    const row: string[] = [], line: string[] = [];
    for (let c = range.c1; c <= range.c2; c++) { row.push(sheet.cells[key(r, c)] ?? ""); line.push(shown(values, r, c)); }
    raws.push(row); lines.push(line.join("\t"));
  }
  return { sheetId: sheet.id, range, raws, cut, text: lines.join("\n") };
}

export function parseTabular(text: string): string[][] {
  const normalized = text.replace(/\r\n/g, "\n").replace(/\r/g, "\n");
  const lines = normalized.split("\n");
  if (lines.length > 1 && lines[lines.length - 1] === "") lines.pop();
  return lines.map(line => line.split("\t"));
}

export function pasteGrid(sheet: Sheet, at: Pos, grid: string[][]): { sheet: Sheet; range: Range } | Problem {
  const changes: Record<string, string> = {};
  grid.forEach((row, i) => row.forEach((raw, j) => { changes[key(at.r + i, at.c + j)] = raw; }));
  const next = writeCells(sheet, changes);
  if (isProblem(next)) return next;
  const width = Math.max(...grid.map(row => row.length));
  return { sheet: next as Sheet, range: { r1: at.r, c1: at.c, r2: at.r + grid.length - 1, c2: at.c + width - 1 } };
}

export function pasteClip(sheet: Sheet, at: Pos, clip: Clip): { sheet: Sheet; range: Range } | Problem {
  const dr = at.r - clip.range.r1, dc = at.c - clip.range.c1;
  const changes: Record<string, string> = {};
  if (clip.cut) {
    for (let r = clip.range.r1; r <= clip.range.r2; r++) for (let c = clip.range.c1; c <= clip.range.c2; c++) changes[key(r, c)] = "";
  }
  clip.raws.forEach((row, i) => row.forEach((raw, j) => {
    changes[key(at.r + i, at.c + j)] = clip.cut ? raw : shiftFormula(raw, dr, dc);
  }));
  const next = writeCells(sheet, changes);
  if (isProblem(next)) return next;
  return { sheet: next as Sheet, range: { r1: at.r, c1: at.c, r2: at.r + clip.raws.length - 1, c2: at.c + clip.raws[0].length - 1 } };
}

// ---------------------------------------------------------------- structure

function moveLine(n: number, kind: "insert" | "delete", at: number): number | null {
  if (kind === "insert") return n >= at ? n + 1 : n;
  if (n === at) return null;
  return n > at ? n - 1 : n;
}

function adjustRange(g: Range, axis: "row" | "col", kind: "insert" | "delete", at: number): Range | null {
  const lo = axis === "row" ? g.r1 : g.c1, hi = axis === "row" ? g.r2 : g.c2;
  let nlo: number, nhi: number;
  if (kind === "insert") { nlo = lo >= at ? lo + 1 : lo; nhi = hi >= at ? hi + 1 : hi; }
  else {
    if (lo === at && hi === at) return null;
    nlo = lo > at ? lo - 1 : lo; nhi = hi >= at ? hi - 1 : hi;
  }
  return axis === "row" ? { ...g, r1: nlo, r2: nhi } : { ...g, c1: nlo, c2: nhi };
}

export function restructure(doc: Doc, sheetId: string, axis: "row" | "col", kind: "insert" | "delete", at: number): Doc {
  const next = updateSheet(doc, sheetId, sheet => {
    const cells: Cells = {};
    for (const [k, raw] of Object.entries(sheet.cells)) {
      const [r, c] = k.split(",").map(Number);
      const moved = moveLine(axis === "row" ? r : c, kind, at);
      if (moved === null) continue;
      const nr = axis === "row" ? moved : r, nc = axis === "col" ? moved : c;
      cells[key(nr, nc)] = structuralFormula(raw, axis, kind, at);
    }
    const rules = sheet.rules.flatMap(rule => { const range = adjustRange(rule.range, axis, kind, at); return range ? [{ ...rule, range }] : []; });
    let filter = sheet.filter;
    if (filter) {
      const range = adjustRange(filter.range, axis, kind, at);
      if (!range) filter = null;
      else {
        const criteria: Record<string, Criterion> = {};
        for (const [col, criterion] of Object.entries(filter.criteria)) {
          const moved = axis === "col" ? moveLine(Number(col), kind, at) : Number(col);
          if (moved !== null) criteria[String(moved)] = criterion;
        }
        filter = { range, criteria };
      }
    }
    return { ...sheet, cells, rules, filter };
  });
  // Pivot tables keep reading the same source block after the structure moves.
  return {
    ...next,
    sheets: next.sheets.map(s => {
      if (!s.pivot || s.pivot.sourceSheetId !== sheetId) return s;
      const range = adjustRange(s.pivot.range, axis, kind, at) ?? s.pivot.range;
      return { ...s, pivot: { ...s.pivot, range } };
    }),
  };
}

// ---------------------------------------------------------------- sort and filter

type SortKey = { kind: number; num: number; text: string };

function sortKey(text: string): SortKey {
  const t = text.trim();
  if (t === "") return { kind: 3, num: 0, text: "" };
  if (/^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$/.test(t)) return { kind: 0, num: Number(t), text: t };
  if (/^\d{4}-\d{1,2}-\d{1,2}/.test(t) || /^\d{1,2}\/\d{1,2}\/\d{4}$/.test(t)) {
    const time = Date.parse(t);
    if (!Number.isNaN(time)) return { kind: 1, num: time, text: t };
  }
  return { kind: 2, num: 0, text: t.toLowerCase() };
}

export function sortRange(sheet: Sheet, range: Range, column: number, descending: boolean, header: boolean): Sheet {
  const values = valuesOf(sheet);
  const first = header ? range.r1 + 1 : range.r1;
  const rows: number[] = [];
  for (let r = first; r <= range.r2; r++) rows.push(r);
  const keyed = rows.map((r, index) => ({ r, index, key: sortKey(shown(values, r, column)) }));
  keyed.sort((a, b) => {
    if (a.key.kind === 3 || b.key.kind === 3) return a.key.kind === b.key.kind ? a.index - b.index : a.key.kind === 3 ? 1 : -1;
    let d = a.key.kind - b.key.kind;
    if (d === 0) d = a.key.kind === 2 ? a.key.text.localeCompare(b.key.text) : a.key.num - b.key.num;
    if (descending) d = -d;
    return d !== 0 ? d : a.index - b.index;
  });
  const cells = { ...sheet.cells };
  for (const r of rows) for (let c = range.c1; c <= range.c2; c++) delete cells[key(r, c)];
  keyed.forEach((entry, i) => {
    const target = first + i;
    for (let c = range.c1; c <= range.c2; c++) {
      const raw = sheet.cells[key(entry.r, c)];
      if (raw !== undefined && raw !== "") cells[key(target, c)] = shiftFormula(raw, target - entry.r, 0);
    }
  });
  return { ...sheet, cells };
}

export function headersOf(sheet: Sheet, range: Range): string[] {
  const values = valuesOf(sheet);
  const out: string[] = [];
  for (let c = range.c1; c <= range.c2; c++) out.push(shown(values, range.r1, c));
  return out;
}

function matches(criterion: Criterion, text: string): boolean {
  if (criterion.values && !criterion.values.includes(text)) return false;
  const cond = criterion.condition;
  if (!cond) return true;
  const t = text.trim();
  switch (cond.type) {
    case "Text contains": return t.toLowerCase().includes(cond.value.trim().toLowerCase());
    case "Greater than": { const a = Number(t), b = Number(cond.value.trim()); return t !== "" && !Number.isNaN(a) && !Number.isNaN(b) && a > b; }
    case "Date is before": { const a = Date.parse(t), b = Date.parse(cond.value.trim()); return !Number.isNaN(a) && !Number.isNaN(b) && a < b; }
    case "Is empty": return t === "";
    case "Is not empty": return t !== "";
    default: return true;
  }
}

export function hiddenRows(sheet: Sheet, values: Record<string, Value>): Set<number> {
  const hidden = new Set<number>();
  const filter = sheet.filter;
  if (!filter) return hidden;
  for (let r = filter.range.r1 + 1; r <= filter.range.r2; r++) {
    for (const [col, criterion] of Object.entries(filter.criteria)) {
      if (!matches(criterion, shown(values, r, Number(col)))) { hidden.add(r); break; }
    }
  }
  return hidden;
}

export function distinctValues(sheet: Sheet, values: Record<string, Value>, column: number): string[] {
  const filter = sheet.filter;
  if (!filter) return [];
  const seen: string[] = [];
  for (let r = filter.range.r1 + 1; r <= filter.range.r2; r++) {
    const text = shown(values, r, column);
    if (!seen.includes(text)) seen.push(text);
  }
  return seen;
}

// ---------------------------------------------------------------- CSV

export function toCsv(sheet: Sheet): string {
  const values = valuesOf(sheet);
  const { rows, cols } = usedExtent(sheet.cells);
  const lines: string[] = [];
  for (let r = 0; r < rows; r++) {
    const fields: string[] = [];
    for (let c = 0; c < cols; c++) {
      const text = shown(values, r, c);
      fields.push(/[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text);
    }
    lines.push(fields.join(","));
  }
  return lines.join("\n");
}

// ---------------------------------------------------------------- pivot

export function computePivot(source: Sheet, pivot: Pivot): { cells: Cells } | Problem {
  const values = valuesOf(source);
  const { range } = pivot;
  const headers = headersOf(source, range);
  const find = (name: string) => headers.findIndex(h => h === name);
  const rowIndex = find(pivot.rows), valueIndex = find(pivot.values);
  const colIndex = pivot.columns ? find(pivot.columns) : -1;
  if (rowIndex < 0 || valueIndex < 0 || (pivot.columns && colIndex < 0)) {
    return { message: "Pivot field is no longer available. Select a new field." };
  }
  type Bucket = { nums: number[]; count: number };
  const rowKeys: string[] = [], colKeys: string[] = [];
  const buckets = new Map<string, Bucket>();
  const bucket = (k: string) => { let b = buckets.get(k); if (!b) { b = { nums: [], count: 0 }; buckets.set(k, b); } return b; };
  let numericSeen = false;
  for (let r = range.r1 + 1; r <= range.r2; r++) {
    const rowKey = shown(values, r, range.c1 + rowIndex);
    const colKey = colIndex >= 0 ? shown(values, r, range.c1 + colIndex) : "";
    const raw = values[key(r, range.c1 + valueIndex)] ?? null;
    const text = display(raw);
    let allEmpty = rowKey === "" && text === "";
    if (colIndex >= 0) allEmpty = allEmpty && colKey === "";
    if (allEmpty) continue;
    if (!rowKeys.includes(rowKey)) rowKeys.push(rowKey);
    if (colIndex >= 0 && !colKeys.includes(colKey)) colKeys.push(colKey);
    const num = numberOf(raw);
    for (const k of [`${rowKey}\u0000${colKey}`, `${rowKey}\u0000*`, `*\u0000${colKey}`, `*\u0000*`]) {
      const b = bucket(k);
      if (text.trim() !== "" && !isError(raw as Value)) b.count++;
      if (!Number.isNaN(num)) b.nums.push(num);
    }
    if (!Number.isNaN(num)) numericSeen = true;
  }
  if (pivot.summarize !== "COUNT" && !numericSeen) return { message: "Value field requires numeric values" };
  const summarize = (k: string): string => {
    const b = buckets.get(k);
    if (pivot.summarize === "COUNT") return String(b ? b.count : 0);
    if (!b || b.nums.length === 0) return pivot.summarize === "SUM" ? "0" : "";
    const sum = b.nums.reduce((s, v) => s + v, 0);
    return formatNumber(pivot.summarize === "SUM" ? sum : sum / b.nums.length);
  };
  const cells: Cells = {};
  const put = (r: number, c: number, v: string) => { if (v !== "") cells[key(r, c)] = /^=/.test(v) ? `'${v}` : v; };
  put(0, 0, pivot.rows);
  if (colIndex < 0) {
    put(0, 1, `${pivot.summarize} of ${pivot.values}`);
    rowKeys.forEach((rk, i) => { put(i + 1, 0, rk); put(i + 1, 1, summarize(`${rk}\u0000`)); });
    put(rowKeys.length + 1, 0, "Grand Total");
    put(rowKeys.length + 1, 1, summarize("*\u0000*"));
  } else {
    colKeys.forEach((ck, j) => put(0, j + 1, ck));
    put(0, colKeys.length + 1, "Grand Total");
    rowKeys.forEach((rk, i) => {
      put(i + 1, 0, rk);
      colKeys.forEach((ck, j) => put(i + 1, j + 1, summarize(`${rk}\u0000${ck}`)));
      put(i + 1, colKeys.length + 1, summarize(`${rk}\u0000*`));
    });
    const last = rowKeys.length + 1;
    put(last, 0, "Grand Total");
    colKeys.forEach((ck, j) => put(last, j + 1, summarize(`*\u0000${ck}`)));
    put(last, colKeys.length + 1, summarize("*\u0000*"));
  }
  return { cells };
}

export { literalValue };
