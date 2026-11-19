import type { UiTriggerContext } from "../ui-runtime";
import { emptyForm } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const item = context.data.pageItem as { id: number; title: string; body: string; bookId: number } | null;
  if (!item) return;
  context.update({ ...emptyForm, "form.id": `page:${item.id}`, "form.title": item.title, "form.body": item.body, "form.bookId": String(item.bookId) });
  context.navigate("editor", { pageId: String(item.id) });
}
