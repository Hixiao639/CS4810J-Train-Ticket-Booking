import type { UiPageProps } from "./ui-runtime";
import { action, Card, entryLink, Favorite, Layout } from "./layout";

type PageItem = { id: number; title: string; body: string; bookId: number; bookName: string; chapterId: number | null; chapterName: string | null; favorite: boolean };

export function Page({ data }: UiPageProps) {
  const item = (data.pageItem ?? null) as PageItem | null;
  return (
    <Layout data={data} page="page">
      {item && (
        <div className="flex gap-6">
          <Card className="flex-1">
            <div className="mb-3 flex gap-2 text-sm text-slate-500">
              <a href={`/books/${item.bookId}`} className={entryLink}>{item.bookName}</a>
              {item.chapterId && <><span aria-hidden="true">›</span><a href={`/chapters/${item.chapterId}`} className={entryLink}>{item.chapterName}</a></>}
            </div>
            <h1 className="text-3xl font-light">{item.title}</h1>
            <div className="mt-4 whitespace-pre-wrap text-base leading-7 text-slate-800">{item.body}</div>
          </Card>
          <aside className="w-56 shrink-0"><Card className="flex flex-col gap-1 p-3">
            <h2 className="mb-1 px-3 text-xs font-semibold uppercase text-slate-500">Actions</h2>
            <button data-testid="UI-page-edit" type="button" className={action}>Edit</button>
            <Favorite data={data} favorite={item.favorite} />
          </Card></aside>
        </div>
      )}
    </Layout>
  );
}
