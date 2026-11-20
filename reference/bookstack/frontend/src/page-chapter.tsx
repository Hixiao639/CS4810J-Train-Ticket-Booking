import type { UiPageProps } from "./ui-runtime";
import { action, Card, EntryList, entryLink, Favorite, Layout, type Item } from "./layout";

type Chapter = { id: number; name: string; description: string; bookId: number; bookName: string; pages: (Item & { title: string; draft: number })[]; favorite: boolean };

export function Page({ data }: UiPageProps) {
  const chapter = (data.chapter ?? null) as Chapter | null;
  const pages = chapter ? chapter.pages.map(page => ({ id: page.id, name: page.title, type: page.draft ? "draft" : "page" })) : [];
  return (
    <Layout data={data} page="chapter">
      {chapter && (
        <div className="flex gap-6">
          <Card className="flex-1">
            <div className="mb-3 text-sm text-slate-500"><a href={`/books/${chapter.bookId}`} className={entryLink}>{chapter.bookName}</a></div>
            <h1 className="text-3xl font-light">{chapter.name}</h1>
            <p className="mt-3 whitespace-pre-wrap text-sm text-slate-700">{chapter.description}</p>
            <EntryList name="Page list" items={pages} empty="No pages in this chapter." hrefOf={item => item.type === "draft" ? `/pages/${item.id}/edit` : `/pages/${item.id}`} />
          </Card>
          <aside className="w-56 shrink-0"><Card className="flex flex-col gap-1 p-3">
            <h2 className="mb-1 px-3 text-xs font-semibold uppercase text-slate-500">Actions</h2>
            <button data-testid="UI-chapter-new-page" type="button" className={action}>New Page</button>
            <Favorite data={data} favorite={chapter.favorite} />
          </Card></aside>
        </div>
      )}
    </Layout>
  );
}
