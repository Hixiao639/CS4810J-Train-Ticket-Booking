import { useEffect, useState } from "react";
import { importWorkbook, listWorkbooks, type WorkbookSummary } from "./api";
import { Link, navigate } from "./router";
import { buttonClass, Dialog, primaryClass } from "./widgets";

// The two most recently updated workbooks are the "recent" links; older ones are listed as buttons.
const RECENT = 2;

export function Home() {
  const [workbooks, setWorkbooks] = useState<WorkbookSummary[] | null>(null);
  const [importing, setImporting] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => { listWorkbooks().then(result => setWorkbooks(result.ok ? result.data.workbooks : [])); }, []);

  const confirmImport = async () => {
    if (busy) return;
    if (!file) { setError("Choose a CSV file to import."); return; }
    setBusy(true);
    const text = await file.text();
    const result = await importWorkbook(file.name, text);
    setBusy(false);
    if (!result.ok) { setError(result.error || "Invalid CSV file format. Import failed."); return; }
    navigate(`/workbooks/${result.data.id}`);
  };

  const recent = (workbooks ?? []).slice(0, RECENT), older = (workbooks ?? []).slice(RECENT);
  return (
    <main className="mx-auto max-w-4xl p-8">
      <header className="mb-6 flex items-center justify-between">
        <h1 className="text-2xl font-semibold">Sheets</h1>
        <div className="flex gap-2">
          <button type="button" className={primaryClass} onClick={() => navigate("/new")}>New blank workbook</button>
          <button type="button" className={buttonClass} onClick={() => { setImporting(true); setError(""); setFile(null); }}>Import CSV</button>
        </div>
      </header>
      <section aria-label="Recent workbooks">
        <h2 className="mb-2 text-sm font-semibold uppercase text-gray-500">Recent workbooks</h2>
        {workbooks === null ? <p className="text-sm text-gray-500">Loading workbooks…</p>
          : workbooks.length === 0 ? <p className="text-sm text-gray-500">No workbooks yet.</p>
          : (
            <ul className="grid grid-cols-2 gap-3">
              {recent.map(w => (
                <li key={w.id}>
                  <Link href={`/workbooks/${w.id}`} aria-label={w.name} className="block rounded-lg border border-gray-200 bg-white p-4 shadow-sm hover:border-green-600">
                    <span className="block font-medium">{w.name}</span>
                    <span className="block text-xs text-gray-500">{`Last updated: ${w.updatedAt}`}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
      </section>
      {older.length > 0 && (
        <section aria-label="Earlier workbooks" className="mt-6">
          <h2 className="mb-2 text-sm font-semibold uppercase text-gray-500">Earlier workbooks</h2>
          <ul className="divide-y divide-gray-100 rounded border border-gray-200 bg-white">
            {older.slice(0, 50).map(w => (
              <li key={w.id}>
                <button type="button" className="flex w-full justify-between px-3 py-2 text-left text-sm hover:bg-gray-50" onClick={() => navigate(`/workbooks/${w.id}`)}>
                  <span>{w.name}</span><span className="text-xs text-gray-500">{w.updatedAt}</span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
      {importing && (
        <Dialog title="Import CSV" onClose={() => setImporting(false)}>
          <label className="block text-sm">CSV file
            <input type="file" accept=".csv,text/csv" aria-label="CSV file" className="mt-1 block w-full text-sm"
              onChange={e => { setFile(e.target.files?.[0] ?? null); setError(""); }} />
          </label>
          {error && <p role="alert" className="mt-2 text-sm text-red-700">{error}</p>}
          <div className="mt-4 flex gap-2">
            <button type="button" className={primaryClass} onClick={confirmImport}>Confirm import</button>
            <button type="button" className={buttonClass} onClick={() => setImporting(false)}>Cancel</button>
          </div>
        </Dialog>
      )}
    </main>
  );
}
