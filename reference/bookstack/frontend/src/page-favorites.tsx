import type { UiPageProps } from "./ui-runtime";
import { Card, EntryList, hrefFor, Layout, list, type Item } from "./layout";

export function Page({ data }: UiPageProps) {
  return (
    <Layout data={data} page="favorites">
      <Card>
        <h1 className="text-3xl font-light">My Favorites</h1>
        <EntryList name="Favorites" items={list<Item>(data.favorites)} empty="You have no favorites yet." hrefOf={item => hrefFor(item.type, item.id)} />
      </Card>
    </Layout>
  );
}
