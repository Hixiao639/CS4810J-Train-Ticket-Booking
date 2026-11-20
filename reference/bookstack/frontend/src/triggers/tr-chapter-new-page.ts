import type { UiTriggerContext } from "../ui-runtime";
import { emptyForm } from "./shared";

export async function handle(context: UiTriggerContext): Promise<void> {
  const chapter = context.data.chapter as { id: number; bookId: number } | null;
  if (!chapter) return;
  context.update({ ...emptyForm, "form.bookId": String(chapter.bookId), "form.chapterId": String(chapter.id) });
  context.navigate("editor-new", { bookId: String(chapter.bookId) });
}
