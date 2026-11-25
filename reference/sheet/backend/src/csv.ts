// RFC 4180 CSV parsing: quoted fields may hold commas, doubled quotes and line breaks.
// Returns null for malformed input (an unclosed quote or text after a closing quote).
export function parseCsv(text: string): string[][] | null {
  const source = text.replace(/^\uFEFF/, "");
  const rows: string[][] = [];
  let row: string[] = [], field = "", i = 0, quoted = false, fieldStarted = false;
  while (i < source.length) {
    const ch = source[i];
    if (quoted) {
      if (ch === '"') {
        if (source[i + 1] === '"') { field += '"'; i += 2; continue; }
        quoted = false; i++;
        const next = source[i];
        if (next !== undefined && next !== "," && next !== "\n" && next !== "\r") return null;
        continue;
      }
      field += ch; i++; continue;
    }
    if (ch === '"' && !fieldStarted) { quoted = true; fieldStarted = true; i++; continue; }
    if (ch === ",") { row.push(field); field = ""; fieldStarted = false; i++; continue; }
    if (ch === "\r" || ch === "\n") {
      row.push(field); rows.push(row); row = []; field = ""; fieldStarted = false;
      i += ch === "\r" && source[i + 1] === "\n" ? 2 : 1;
      continue;
    }
    field += ch; fieldStarted = true; i++;
  }
  if (quoted) return null;
  if (fieldStarted || field !== "" || row.length > 0) { row.push(field); rows.push(row); }
  return rows.length > 0 ? rows : null;
}
