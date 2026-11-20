import type { UiPageProps } from "./ui-runtime";
import { action, Card, EntryList, Layout, list, type Item } from "./layout";

export function Page({ data }: UiPageProps) {
  return (
    <Layout data={data} page="books">
      <div className="flex gap-6">
        <Card className="flex-1">
          <h1 className="text-3xl font-light">Books</h1>
          <EntryList name="Book list" items={list<Item>(data.books)} empty="No books have been created." hrefOf={item => `/books/${item.id}`} />
        </Card>
        <aside className="w-56 shrink-0"><Card className="p-3"><h2 className="mb-2 px-3 text-xs font-semibold uppercase text-slate-500">Actions</h2>
          <button data-testid="UI-new-book" type="button" className={action}>Create New Book</button></Card></aside>
      </div>
    </Layout>
  );
}
