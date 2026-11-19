import type { UiPageProps } from "./ui-runtime";
import { action, Card, Confirm, danger, EntryList, Favorite, Layout, list, Tags, text, type Item } from "./layout";

type Shelf = { id: number; name: string; description: string; tags: string; bootstrap: number; books: Item[]; favorite: boolean };

export function Page({ data }: UiPageProps) {
  const shelf = (data.shelf ?? null) as Shelf | null;
  return (
    <Layout data={data} page="shelf">
      {shelf && (
        <div className="flex gap-6">
          <Card className="flex-1">
            <h1 className="text-3xl font-light">{shelf.name}</h1>
            <p className="mt-3 whitespace-pre-wrap text-sm text-slate-700">{shelf.description}</p>
            <Tags value={shelf.tags} />
            <EntryList name="Book list" items={list<Item>(shelf.books)} empty="No books are on this shelf." hrefOf={item => `/books/${item.id}`} />
            <Confirm data={data} testid="UI-shelf-confirm-delete" message={`Are you sure you want to delete the shelf "${text(shelf.name)}"? Books on it will not be deleted.`} />
          </Card>
          <aside className="w-56 shrink-0"><Card className="flex flex-col gap-1 p-3">
            <h2 className="mb-1 px-3 text-xs font-semibold uppercase text-slate-500">Actions</h2>
            <button data-testid="UI-new-shelf" type="button" className={action}>New Shelf</button>
            <button data-testid="UI-shelf-create-book" type="button" className={action}>Create New Book</button>
            {!shelf.bootstrap && <button data-testid="UI-shelf-edit" type="button" className={action}>Edit</button>}
            {!shelf.bootstrap && <button data-testid="UI-shelf-delete" type="button" className={danger}>Delete</button>}
            <Favorite data={data} favorite={shelf.favorite} />
          </Card></aside>
        </div>
      )}
    </Layout>
  );
}
