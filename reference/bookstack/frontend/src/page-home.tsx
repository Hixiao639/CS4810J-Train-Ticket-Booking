import type { UiPageProps } from "./ui-runtime";
import { Card, EntryList, hrefFor, Layout, list, user, type Item } from "./layout";

export function Page({ data }: UiPageProps) {
  const dashboard = (data.dashboard ?? {}) as Record<string, unknown>;
  const recent = <EntryList name="Recently Updated Pages" items={list<Item>(dashboard.recentPages)} empty="No pages have been updated yet." hrefOf={item => `/pages/${item.id}`} />;
  if (!user(data)) {
    return (
      <Layout data={data} page="home">
        <Card><h1 className="text-2xl font-light">Welcome to the knowledge base</h1><p className="mt-2 text-sm text-slate-600">Browse shelves and books, or log in to see your personal dashboard.</p></Card>
        <Card className="mt-6">{recent}</Card>
      </Layout>
    );
  }
  return (
    <Layout data={data} page="home">
      <div className="grid gap-6 md:grid-cols-3">
        <div className="flex flex-col gap-6">
          <Card><EntryList name="My Recent Drafts" items={list<Item>(dashboard.drafts)} empty="You have no drafts." hrefOf={item => `/pages/${item.id}/edit`} /></Card>
          <Card>
            <EntryList name="My Most Viewed Favorites" items={list<Item>(dashboard.favorites)} empty="You have no favorites yet." hrefOf={item => hrefFor(item.type, item.id)} />
            <a href="/favorites" className="mt-3 inline-block text-sm text-sky-800 hover:underline">View All Favorites</a>
          </Card>
        </div>
        <Card><EntryList name="My Recently Viewed" items={list<Item>(dashboard.viewed)} empty="You have not viewed any content yet." hrefOf={item => hrefFor(item.type, item.id)} /></Card>
        <Card>{recent}</Card>
      </div>
    </Layout>
  );
}
