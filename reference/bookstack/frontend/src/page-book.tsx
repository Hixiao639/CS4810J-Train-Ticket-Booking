import type { UiPageProps } from "./ui-runtime";
import { action, Card, Confirm, danger, EntryList, entryLink, Favorite, Layout, list, Tags, type Item } from "./layout";

type Book = { id: number; name: string; description: string; tags: string; shelves: Item[]; chapters: Item[]; pages: (Item & { title: string; draft: number })[]; favorite: boolean };

export function Page({ data }: UiPageProps) {
  const book = (data.book ?? null) as Book | null;
  const pages = book ? book.pages.map(page => ({ id: page.id, name: page.title, type: page.draft ? "draft" : "page" })) : [];
  return (
    <Layout data={data} page="book">
      {book && (
        <div className="flex gap-6">
          <Card className="flex-1">
            {book.shelves.length > 0 && (
              <div className="mb-3 flex items-center gap-2 text-sm text-slate-500">
                <a href={`/shelves/${book.shelves[0].id}`} className={entryLink}>{book.shelves[0].name}</a>
                <span aria-hidden="true">›</span><span>Book</span>
              </div>
            )}
            <h1 className="text-3xl font-light">{book.name}</h1>
            <p className="mt-3 whitespace-pre-wrap text-sm text-slate-700">{book.description}</p>
            <Tags value={book.tags} />
            <EntryList name="Chapter list" items={list<Item>(book.chapters)} empty="No chapters in this book." hrefOf={item => `/chapters/${item.id}`} />
            <EntryList name="Page list" items={pages} empty="No pages in this book." hrefOf={item => item.type === "draft" ? `/pages/${item.id}/edit` : `/pages/${item.id}`} />
            <Confirm data={data} testid="UI-book-confirm-delete" message="Are you sure you want to delete this book? All its chapters and pages will be removed." />
          </Card>
          <aside className="w-56 shrink-0"><Card className="flex flex-col gap-1 p-3">
            <h2 className="mb-1 px-3 text-xs font-semibold uppercase text-slate-500">Actions</h2>
            <button data-testid="UI-new-page" type="button" className={action}>New Page</button>
            <button data-testid="UI-new-chapter" type="button" className={action}>New Chapter</button>
            <button data-testid="UI-book-edit" type="button" className={action}>Edit</button>
            <button data-testid="UI-book-delete" type="button" className={danger}>Delete</button>
            <Favorite data={data} favorite={book.favorite} />
          </Card></aside>
        </div>
      )}
    </Layout>
  );
}
