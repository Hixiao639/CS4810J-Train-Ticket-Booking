import type { UiTriggerContext } from "../ui-runtime";

export async function handle(context: UiTriggerContext): Promise<void> {
  const targets: [string, string][] = [["pageItem", "page"], ["chapter", "chapter"], ["book", "book"], ["shelf", "shelf"]];
  const page = context.params;
  const key = page.pageId ? "pageItem" : page.chapterId ? "chapter" : page.bookId ? "book" : "shelf";
  const type = targets.find(([name]) => name === key)![1];
  const item = context.data[key] as { id: number; favorite: boolean } | null;
  if (!item) return;
  const favorite = !item.favorite;
  const response = await context.api("API-favorite-set", { params: { type, id: String(item.id) }, body: { favorite } });
  if (response.status === 200) context.update({ [key]: { ...item, favorite } });
}
