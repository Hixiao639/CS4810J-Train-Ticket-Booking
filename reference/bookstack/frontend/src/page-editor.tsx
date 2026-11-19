import type { UiPageProps } from "./ui-runtime";
import { Card, Confirm, Layout, primary, secondary, text, user } from "./layout";

// Page editor for new pages, existing pages and owned drafts (REQ-6.1, 6.2, 6.4).
export function Page({ data }: UiPageProps) {
  const draft = data["form.draft"] === true;
  const error = text(data["form.error"]);
  return (
    <Layout data={data} page="editor">
      <Card className="mx-auto max-w-4xl">
        {draft && <p className="mb-3 text-sm text-amber-700">Editing draft</p>}
        {error && <p role="alert" className="mb-3 rounded bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
        <input data-testid="UI-page-title" aria-label="Page title" placeholder="Page title" className="w-full border-b border-slate-200 py-2 text-3xl font-light outline-none focus:border-sky-600" />
        <textarea data-testid="UI-page-body" aria-label="Page content" placeholder="Write your page content here..." rows={14}
          className="mt-4 w-full rounded border border-slate-200 p-3 text-base outline-none focus:border-sky-600" />
        <div className="mt-4 flex flex-wrap items-center justify-end gap-2">
          {draft && <button data-testid="UI-draft-delete" type="button" className="mr-auto rounded px-4 py-2 text-sm text-red-700 hover:bg-red-50">Delete Draft</button>}
          <button data-testid="UI-page-cancel" type="button" className={secondary}>Cancel</button>
          {user(data) && <button data-testid="UI-page-save-draft" type="button" className={secondary}>Save Draft</button>}
          <button data-testid="UI-page-save" type="button" className={primary}>Save Page</button>
        </div>
        <Confirm data={data} testid="UI-draft-confirm-delete" message="Are you sure you want to delete this draft?" />
      </Card>
    </Layout>
  );
}
