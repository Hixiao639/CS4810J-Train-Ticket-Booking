import { useState, type FormEvent } from "react";
import { createWorkbook } from "./api";
import { navigate } from "./router";
import { buttonClass, inputClass, primaryClass } from "./widgets";

export function NewWorkbook() {
  const [name, setName] = useState("Untitled workbook");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    const result = await createWorkbook(name);
    setBusy(false);
    if (!result.ok) { setError(result.error || "The workbook could not be created. Try again."); return; }
    navigate(`/workbooks/${result.data.id}`, { replace: true });
  };
  return (
    <main className="mx-auto max-w-lg p-8">
      <h1 className="mb-6 text-2xl font-semibold">New blank workbook</h1>
      <form onSubmit={submit} className="space-y-4 rounded-lg border border-gray-200 bg-white p-6 shadow-sm">
        <label className="block text-sm font-medium">New workbook title
          <input className={`${inputClass} mt-1`} value={name} onChange={e => setName(e.target.value)} />
        </label>
        {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
        <div className="flex gap-2">
          <button type="submit" className={primaryClass} disabled={busy}>Create</button>
          <button type="button" className={buttonClass} onClick={() => navigate("/")}>Cancel</button>
        </div>
      </form>
    </main>
  );
}
