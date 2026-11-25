// Formula engine: tokenizer, parser, evaluator and reference rewriting for A1-style formulas.
// Cells are keyed "r,c" (0-based). Errors are the strings #DIV/0!, #REF!, #NAME?, #ERROR!, #VALUE!.

export type ErrorValue = { error: string };
export type Value = number | string | boolean | null | ErrorValue;
export type Cells = Record<string, string>;

export const key = (r: number, c: number) => `${r},${c}`;

export function colName(c: number): string {
  let s = "";
  let n = c;
  do { s = String.fromCharCode(65 + (n % 26)) + s; n = Math.floor(n / 26) - 1; } while (n >= 0);
  return s;
}
export function colIndex(letters: string): number {
  return letters.toUpperCase().split("").reduce((v, ch) => v * 26 + ch.charCodeAt(0) - 64, 0) - 1;
}
export const cellName = (r: number, c: number) => `${colName(c)}${r + 1}`;
export function parseCellName(name: string): { r: number; c: number } | null {
  const m = /^([A-Za-z]{1,3})(\d+)$/.exec(name.trim());
  if (!m || Number(m[2]) < 1) return null;
  return { r: Number(m[2]) - 1, c: colIndex(m[1]) };
}

export const isError = (v: Value): v is ErrorValue => typeof v === "object" && v !== null && "error" in v;
const err = (code: string): ErrorValue => ({ error: code });
const NUMBER = /^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$/;

// ---------------------------------------------------------------- tokens

type Tok =
  | { t: "num"; v: number; s: number; e: number }
  | { t: "str"; v: string; s: number; e: number }
  | { t: "ref"; absC: boolean; c: number; absR: boolean; r: number; bad: boolean; s: number; e: number }
  | { t: "func"; v: string; s: number; e: number }
  | { t: "name"; v: string; s: number; e: number }
  | { t: "errlit"; v: string; s: number; e: number }
  | { t: "op"; v: string; s: number; e: number };

const REF = /^(\$?)([A-Za-z]{1,3})(\$?)(\d+)(?![A-Za-z0-9_(])/;

function tokenize(src: string): Tok[] | null {
  const out: Tok[] = [];
  let i = 0;
  while (i < src.length) {
    const ch = src[i];
    if (/\s/.test(ch)) { i++; continue; }
    const rest = src.slice(i);
    let m: RegExpExecArray | null;
    if ((m = /^(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?/.exec(rest))) {
      out.push({ t: "num", v: Number(m[0]), s: i, e: i + m[0].length }); i += m[0].length; continue;
    }
    if (ch === '"') {
      let j = i + 1, v = "";
      while (j < src.length) {
        if (src[j] === '"') { if (src[j + 1] === '"') { v += '"'; j += 2; continue; } break; }
        v += src[j++];
      }
      if (j >= src.length) return null;
      out.push({ t: "str", v, s: i, e: j + 1 }); i = j + 1; continue;
    }
    if ((m = /^#(REF!|DIV\/0!|NAME\?|ERROR!|VALUE!|N\/A)/i.exec(rest))) {
      out.push({ t: "errlit", v: m[0].toUpperCase(), s: i, e: i + m[0].length }); i += m[0].length; continue;
    }
    if ((m = /^([A-Za-z_][A-Za-z0-9_.]*)\s*\(/.exec(rest))) {
      out.push({ t: "func", v: m[1].toUpperCase(), s: i, e: i + m[1].length }); i += m[1].length; continue;
    }
    if ((m = REF.exec(rest))) {
      const row = Number(m[4]);
      out.push({ t: "ref", absC: m[1] === "$", c: colIndex(m[2]), absR: m[3] === "$", r: row - 1, bad: row < 1, s: i, e: i + m[0].length });
      i += m[0].length; continue;
    }
    if ((m = /^[A-Za-z_][A-Za-z0-9_.]*/.exec(rest))) {
      out.push({ t: "name", v: m[0].toUpperCase(), s: i, e: i + m[0].length }); i += m[0].length; continue;
    }
    if ((m = /^(<=|>=|<>|[-+*/^&=<>(),:%])/.exec(rest))) {
      out.push({ t: "op", v: m[0], s: i, e: i + m[0].length }); i += m[0].length; continue;
    }
    return null;
  }
  return out;
}

// ---------------------------------------------------------------- parser

type Node =
  | { k: "num"; v: number }
  | { k: "str"; v: string }
  | { k: "bool"; v: boolean }
  | { k: "err"; v: string }
  | { k: "ref"; r: number; c: number; bad: boolean }
  | { k: "range"; r1: number; c1: number; r2: number; c2: number; bad: boolean }
  | { k: "un"; op: string; a: Node }
  | { k: "bin"; op: string; a: Node; b: Node }
  | { k: "call"; name: string; args: Node[] }
  | { k: "badname"; v: string };

class ParseError extends Error {}

function parse(tokens: Tok[]): Node {
  let p = 0;
  const peek = () => tokens[p];
  const isOp = (v: string) => { const t = tokens[p]; return !!t && t.t === "op" && t.v === v; };
  const expectOp = (v: string) => { if (!isOp(v)) throw new ParseError(v); p++; };

  function comparison(): Node {
    let a = concat();
    while (peek() && peek().t === "op" && ["=", "<>", "<", ">", "<=", ">="].includes((peek() as { v: string }).v)) {
      const op = (tokens[p++] as { v: string }).v; a = { k: "bin", op, a, b: concat() };
    }
    return a;
  }
  function concat(): Node {
    let a = additive();
    while (isOp("&")) { p++; a = { k: "bin", op: "&", a, b: additive() }; }
    return a;
  }
  function additive(): Node {
    let a = term();
    while (isOp("+") || isOp("-")) { const op = (tokens[p++] as { v: string }).v; a = { k: "bin", op, a, b: term() }; }
    return a;
  }
  function term(): Node {
    let a = power();
    while (isOp("*") || isOp("/")) { const op = (tokens[p++] as { v: string }).v; a = { k: "bin", op, a, b: power() }; }
    return a;
  }
  function power(): Node {
    let a = unary();
    while (isOp("^")) { p++; a = { k: "bin", op: "^", a, b: unary() }; }
    return a;
  }
  function unary(): Node {
    if (isOp("-") || isOp("+")) { const op = (tokens[p++] as { v: string }).v; return { k: "un", op, a: unary() }; }
    let node = primary();
    while (isOp("%")) { p++; node = { k: "bin", op: "/", a: node, b: { k: "num", v: 100 } }; }
    return node;
  }
  function primary(): Node {
    const t = peek();
    if (!t) throw new ParseError("end");
    p++;
    switch (t.t) {
      case "num": return { k: "num", v: t.v };
      case "str": return { k: "str", v: t.v };
      case "errlit": return { k: "err", v: t.v };
      case "name":
        if (t.v === "TRUE" || t.v === "FALSE") return { k: "bool", v: t.v === "TRUE" };
        return { k: "badname", v: t.v };
      case "ref": {
        if (isOp(":")) {
          p++;
          const u = tokens[p++];
          if (!u || u.t !== "ref") throw new ParseError("range");
          return { k: "range", r1: Math.min(t.r, u.r), c1: Math.min(t.c, u.c), r2: Math.max(t.r, u.r), c2: Math.max(t.c, u.c), bad: t.bad || u.bad };
        }
        return { k: "ref", r: t.r, c: t.c, bad: t.bad };
      }
      case "func": {
        expectOp("(");
        const args: Node[] = [];
        if (!isOp(")")) {
          args.push(comparison());
          while (isOp(",")) { p++; args.push(comparison()); }
        }
        expectOp(")");
        return { k: "call", name: t.v, args };
      }
      case "op":
        if (t.v === "(") { const inner = comparison(); expectOp(")"); return inner; }
        throw new ParseError(t.v);
    }
  }
  const node = comparison();
  if (p !== tokens.length) throw new ParseError("trailing");
  return node;
}

// ---------------------------------------------------------------- evaluation

const FUNCTIONS = new Set(["SUM", "AVERAGE", "COUNT", "MIN", "MAX", "ABS", "ROUND", "IF", "COUNTA"]);

export function literalValue(raw: string): Value {
  if (raw === "") return null;
  if (raw.startsWith("'")) return raw.slice(1);
  const trimmed = raw.trim();
  if (NUMBER.test(trimmed)) return Number(trimmed);
  return raw;
}

/** Evaluates every non-empty cell of a sheet; circular references become #REF!. */
export function evaluateSheet(cells: Cells): Record<string, Value> {
  const memo: Record<string, Value> = {};
  const visiting = new Set<string>();
  const parsed: Record<string, Node | ErrorValue> = {};

  function nodeFor(k: string, raw: string): Node | ErrorValue {
    if (parsed[k]) return parsed[k];
    const body = raw.slice(1);
    const tokens = tokenize(body);
    let result: Node | ErrorValue;
    if (!tokens || tokens.length === 0) result = err("#ERROR!");
    else {
      try { result = parse(tokens); } catch { result = err("#ERROR!"); }
    }
    parsed[k] = result;
    return result;
  }

  function cell(r: number, c: number): Value {
    const k = key(r, c);
    if (k in memo) return memo[k];
    const raw = cells[k] ?? "";
    if (!raw.startsWith("=") ) return (memo[k] = literalValue(raw));
    if (visiting.has(k)) return err("#REF!");
    visiting.add(k);
    const node = nodeFor(k, raw);
    let value: Value;
    if (isError(node as Value)) value = node as ErrorValue;
    else {
      try { value = evaluate(node as Node); } catch (e) { value = e instanceof CycleError ? err("#REF!") : err("#ERROR!"); }
    }
    visiting.delete(k);
    if (value === null) value = 0;
    // A formula that reached a cell already on the stack is part of a cycle.
    memo[k] = value;
    return value;
  }

  class CycleError extends Error {}

  function deref(r: number, c: number): Value {
    const k = key(r, c);
    if (visiting.has(k)) throw new CycleError();
    return cell(r, c);
  }

  function toNumber(v: Value): number | ErrorValue {
    if (isError(v)) return v;
    if (v === null) return 0;
    if (typeof v === "number") return v;
    if (typeof v === "boolean") return v ? 1 : 0;
    const t = v.trim();
    if (t === "") return 0;
    if (NUMBER.test(t)) return Number(t);
    if (/^true$/i.test(t)) return 1;
    if (/^false$/i.test(t)) return 0;
    return err("#VALUE!");
  }

  function flatten(args: Node[]): { values: number[]; error: ErrorValue | null } {
    const values: number[] = [];
    for (const a of args) {
      if (a.k === "range") {
        if (a.bad) return { values, error: err("#REF!") };
        for (let r = a.r1; r <= a.r2; r++) for (let c = a.c1; c <= a.c2; c++) {
          const v = deref(r, c);
          if (isError(v)) return { values, error: v };
          // Only numbers stored as numbers (or numeric text) count; text and booleans in ranges are skipped.
          if (typeof v === "number") values.push(v);
        }
      } else {
        const v = evaluate(a);
        if (isError(v)) return { values, error: v };
        if (a.k === "ref") { if (typeof v === "number") values.push(v); continue; }
        const n = toNumber(v);
        if (isError(n)) return { values, error: n };
        values.push(n);
      }
    }
    return { values, error: null };
  }

  function evaluate(n: Node): Value {
    switch (n.k) {
      case "num": return n.v;
      case "str": return n.v;
      case "bool": return n.v;
      case "err": return err(n.v);
      case "badname": return err("#NAME?");
      case "ref": return n.bad ? err("#REF!") : deref(n.r, n.c);
      case "range": return n.bad ? err("#REF!") : err("#VALUE!");
      case "un": {
        const v = toNumber(evaluate(n.a));
        if (isError(v)) return v;
        return n.op === "-" ? -v : v;
      }
      case "bin": {
        const a = evaluate(n.a), b = evaluate(n.b);
        if (isError(a)) return a;
        if (isError(b)) return b;
        if (n.op === "&") return `${display(a)}${display(b)}`;
        if (["=", "<>", "<", ">", "<=", ">="].includes(n.op)) {
          const x = typeof a === "string" || typeof b === "string" ? String(display(a)).toLowerCase() : toNumber(a);
          const y = typeof a === "string" || typeof b === "string" ? String(display(b)).toLowerCase() : toNumber(b);
          if (isError(x as Value)) return x as ErrorValue;
          if (isError(y as Value)) return y as ErrorValue;
          switch (n.op) {
            case "=": return x === y;
            case "<>": return x !== y;
            case "<": return x < y;
            case ">": return x > y;
            case "<=": return x <= y;
            default: return x >= y;
          }
        }
        const x = toNumber(a), y = toNumber(b);
        if (isError(x)) return x;
        if (isError(y)) return y;
        switch (n.op) {
          case "+": return x + y;
          case "-": return x - y;
          case "*": return x * y;
          case "/": return y === 0 ? err("#DIV/0!") : x / y;
          default: return Math.pow(x, y);
        }
      }
      case "call": {
        if (!FUNCTIONS.has(n.name)) return err("#NAME?");
        if (n.name === "IF") {
          if (n.args.length < 2) return err("#ERROR!");
          const cond = evaluate(n.args[0]);
          if (isError(cond)) return cond;
          const truthy = typeof cond === "string" ? cond !== "" : Boolean(cond);
          return truthy ? evaluate(n.args[1]) : (n.args[2] ? evaluate(n.args[2]) : false);
        }
        if (n.name === "COUNTA") {
          let count = 0;
          for (const a of n.args) {
            if (a.k === "range") { for (let r = a.r1; r <= a.r2; r++) for (let c = a.c1; c <= a.c2; c++) { const v = deref(r, c); if (v !== null && v !== "") count++; } }
            else { const v = evaluate(a); if (v !== null && v !== "") count++; }
          }
          return count;
        }
        const { values, error } = flatten(n.args);
        if (error) return error;
        switch (n.name) {
          case "SUM": return values.reduce((s, v) => s + v, 0);
          case "AVERAGE": return values.length ? values.reduce((s, v) => s + v, 0) / values.length : err("#DIV/0!");
          case "COUNT": return values.length;
          case "MIN": return values.length ? Math.min(...values) : 0;
          case "MAX": return values.length ? Math.max(...values) : 0;
          case "ABS": return values.length ? Math.abs(values[0]) : err("#ERROR!");
          default: {
            const digits = values[1] ?? 0, f = Math.pow(10, digits);
            return values.length ? Math.round(values[0] * f) / f : err("#ERROR!");
          }
        }
      }
    }
  }

  for (const k of Object.keys(cells)) {
    const [r, c] = k.split(",").map(Number);
    cell(r, c);
  }
  return memo;
}

export function formatNumber(n: number): string {
  if (!Number.isFinite(n)) return "#DIV/0!";
  if (Number.isInteger(n)) return String(n);
  return String(Number(n.toPrecision(12)));
}

export function display(v: Value): string {
  if (v === null) return "";
  if (isError(v)) return v.error;
  if (typeof v === "number") return formatNumber(v);
  if (typeof v === "boolean") return v ? "TRUE" : "FALSE";
  return v;
}

// ---------------------------------------------------------------- reference rewriting

type RefPos = { r: number; c: number };

function refText(absC: boolean, c: number, absR: boolean, r: number) {
  return `${absC ? "$" : ""}${colName(c)}${absR ? "$" : ""}${r + 1}`;
}

/**
 * Rewrites every reference in a formula. `single` maps one reference (null → #REF!);
 * `range` maps a range's corners (null → #REF!). Non-formulas are returned unchanged.
 */
export function rewriteRefs(
  raw: string,
  single: (p: RefPos & { absR: boolean; absC: boolean }) => RefPos | null,
  range?: (a: RefPos & { absR: boolean; absC: boolean }, b: RefPos & { absR: boolean; absC: boolean }) => [RefPos, RefPos] | null,
): string {
  if (!raw.startsWith("=")) return raw;
  const body = raw.slice(1);
  const tokens = tokenize(body);
  if (!tokens) return raw;
  let out = "", last = 0;
  for (let i = 0; i < tokens.length; i++) {
    const t = tokens[i];
    if (t.t !== "ref" || t.bad) continue;
    const next = tokens[i + 1], after = tokens[i + 2];
    if (next && next.t === "op" && next.v === ":" && after && after.t === "ref" && !after.bad) {
      const a = { r: t.r, c: t.c, absR: t.absR, absC: t.absC }, b = { r: after.r, c: after.c, absR: after.absR, absC: after.absC };
      let mapped: [RefPos, RefPos] | null;
      if (range) mapped = range(a, b);
      else { const x = single(a), y = single(b); mapped = x && y ? [x, y] : null; }
      out += body.slice(last, t.s);
      out += mapped && mapped[0].r >= 0 && mapped[0].c >= 0 && mapped[1].r >= 0 && mapped[1].c >= 0
        ? `${refText(t.absC, mapped[0].c, t.absR, mapped[0].r)}:${refText(after.absC, mapped[1].c, after.absR, mapped[1].r)}`
        : "#REF!";
      last = after.e;
      i += 2;
      continue;
    }
    const mapped = single({ r: t.r, c: t.c, absR: t.absR, absC: t.absC });
    out += body.slice(last, t.s);
    out += mapped && mapped.r >= 0 && mapped.c >= 0 ? refText(t.absC, mapped.c, t.absR, mapped.r) : "#REF!";
    last = t.e;
  }
  out += body.slice(last);
  return `=${out}`;
}

/** Copy semantics: relative parts move by the offset, absolute parts stay. */
export function shiftFormula(raw: string, dr: number, dc: number): string {
  return rewriteRefs(raw, p => ({ r: p.absR ? p.r : p.r + dr, c: p.absC ? p.c : p.c + dc }));
}

/** Structural change along one axis: insert `count` lines at `at`, or delete line `at`. */
export function structuralFormula(raw: string, axis: "row" | "col", kind: "insert" | "delete", at: number): string {
  const get = (p: RefPos) => (axis === "row" ? p.r : p.c);
  const set = (p: RefPos, v: number): RefPos => (axis === "row" ? { r: v, c: p.c } : { r: p.r, c: v });
  if (kind === "insert") {
    return rewriteRefs(raw, p => set(p, get(p) >= at ? get(p) + 1 : get(p)));
  }
  return rewriteRefs(
    raw,
    p => (get(p) === at ? null : set(p, get(p) > at ? get(p) - 1 : get(p))),
    (a, b) => {
      const lo = Math.min(get(a), get(b)), hi = Math.max(get(a), get(b));
      if (lo === at && hi === at) return null;
      const nlo = lo > at ? lo - 1 : lo, nhi = hi >= at ? hi - 1 : hi;
      const first = get(a) <= get(b);
      return first ? [set(a, nlo), set(b, nhi)] : [set(a, nhi), set(b, nlo)];
    },
  );
}
