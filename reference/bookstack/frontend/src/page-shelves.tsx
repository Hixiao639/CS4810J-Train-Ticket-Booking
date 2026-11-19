import type { UiPageProps } from "./ui-runtime";
import { Card, EntryList, Layout, list, type Item } from "./layout";

export function Page({ data }: UiPageProps) {
  return (
    <Layout data={data} page="shelves">
      <Card>
        <h1 className="text-3xl font-light">Shelves</h1>
        <EntryList name="Shelf list" items={list<Item>(data.shelves)} empty="No shelves have been created." hrefOf={item => `/shelves/${item.id}`} />
      </Card>
    </Layout>
  );
}
